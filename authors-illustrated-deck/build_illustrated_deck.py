#!/usr/bin/env python3
"""
Package the painted author portraits into an importable `.kennitdeck`.

Deliberately NOT bundled into the app. Most of these portraits are AI-generated from the
public-domain originals, and some people reasonably object to AI imagery, so this deck
ships from the website as an optional download rather than seeding on launch like
Presidents and Authors do. `tools/gen_xcodeproj.py` lists this folder in
`IMPORT_ONLY_DECK_DIRS` so a built deck here can never be picked up by the bundling
glob by accident.

A handful of authors were already painted from life — Shakespeare's Chandos portrait,
Lawrence's Walter Scott, Branwell's Charlotte Brontë — so repainting them would gain
nothing, and those originals are used as they are. `is_ai_painted` decides which is
which from the filename, and every build writes a `build-log-<roster>.json` recording it
per author: the deck says of itself that only some portraits are AI-generated, and that
claim has to be backed by something.

Names, `about` text, and the relationship links are reused verbatim from `authors-deck`
— only the portraits differ — but under a distinct deck id, so a user can hold both at
once and `DeckDeduplicator` won't collapse them into each other.

Workflow (see README.md):
  1. extract_originals.py            → originals/ + sources.json
  2. paint each one, by hand         → painted/<name>-painted*.png
     (or drop an already-painted original straight in, under its Commons name)
  3. this script                     → Authors-Illustrated.kennitdeck

Partial runs are the normal case while painting: by default this builds a deck from
whatever is painted so far and reports who's still outstanding.

Usage:
  python3 authors-illustrated-deck/build_illustrated_deck.py
  python3 authors-illustrated-deck/build_illustrated_deck.py --require-all
  python3 authors-illustrated-deck/build_illustrated_deck.py --max-dimension 1600
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
# `authors-deck` stays in the app repo — it is bundled into the app. Sibling
# checkouts by default, as states-deck does for map-generation-toolset.
DEFAULT_APP_REPO = REPO.parent / "Kennit-App"
AUTHORS_MANIFEST = DEFAULT_APP_REPO / "authors-deck" / ".build_deck" / "manifest.json"
SOURCES = SCRIPT_DIR / "sources.json"

ROSTERS = SCRIPT_DIR / "rosters.json"

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".heic"}


def person_id(deck_id: str, source_id: str) -> str:
    """Namespace a deck's people so they can't collide with any other deck's.

    `StableID.uuid(for:)` hashes a manifest person id under a fixed namespace with no
    deck component, so reusing `auth-twain` verbatim would mint the *same* Person UUID
    as `authors-deck` — and `LinkService.fetchPerson(id:)` resolves a UUID by scanning
    every Person in the store and taking the first match. A user holding both decks
    could then have a relationship link resolve to the other deck's Twain.

    Note this keys off the *roster's* deck id, not a module constant: the full and
    13-author builds are separate decks a user may well hold at once, so they need
    separate person namespaces from each other too, not just from `authors-deck`.
    """
    return f"{deck_id}-{source_id}"


def normalize(text: str) -> str:
    """Casefolded, accent-stripped, alphanumerics only.

    So `Emily_Brontë_by_Patrick...`, `Emily_Bronte-painted-by-chatgpt` and `Emily Brontë`
    all reduce to comparable keys — separators, capitalisation and diacritics are exactly
    the things that differ between a Commons filename and what a human types.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return "".join(c for c in stripped.lower() if c.isalnum())


def portrait_files(search_dirs: list[Path]) -> list[Path]:
    """Every candidate final portrait, deduplicated by name across the search dirs.

    Anything in `painted/` is a candidate regardless of its name: a handful of authors
    were already painted from life — Shakespeare's Chandos portrait, Lawrence's Scott —
    and repainting an oil painting into an oil painting gains nothing, so those originals
    are used as-is.
    """
    seen, found = set(), []
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() not in IMAGE_SUFFIXES or path.name in seen:
                continue
            seen.add(path.name)
            found.append(path)
    return found


def is_ai_painted(path: Path) -> bool:
    """Whether a portrait came from the image model rather than being an original.

    `painted` in the filename is the marker. This decides what the deck *claims* about
    itself, so it has to stay accurate: the whole reason this deck is import-only rather
    than bundled is that its portraits are AI-generated, and saying that of a Lawrence
    oil painting would be as wrong as failing to say it of a generated one.
    """
    return "painted" in path.stem.lower()


def portrait_for(entry: dict, candidates: list[Path]) -> tuple[Path | None, list[Path]]:
    """The portrait to use for one author, plus any others it beat.

    Matched on a normalised prefix of *either* the original's filename stem or the
    author's display name, because both are reasonable things to name the output after —
    the Commons stem if you keep what `extract_originals.py` produced, the author's name
    if you're typing it yourself. The trailing `-painted-by-chatgpt` and friends are
    ignored either way.

    **An AI-painted file always beats an original.** Both can legitimately be sitting in
    `painted/` at once: an author starts out using their original, then gets painted
    later, and the original doesn't remove itself. Ranking by key length alone would hand
    the win to the original — its Commons stem is far longer than a typed display name —
    so the deck would quietly keep the picture you'd just replaced. Painting a portrait
    is a deliberate act; if one exists, it's the one you meant.

    Ties below that go to the longest matching key, so `Emily Brontë` can't lose to a
    shorter key that happens to also prefix the filename.
    """
    keys = [normalize(Path(entry["original"]).stem), normalize(entry["displayName"])]
    matches = []
    for path in candidates:
        name = normalize(path.stem)
        best_key = max((len(k) for k in keys if k and name.startswith(k)), default=0)
        if best_key:
            matches.append((is_ai_painted(path), best_key, len(path.stem), path))
    if not matches:
        return None, []
    matches.sort(key=lambda m: (m[0], m[1], m[2]), reverse=True)
    return matches[0][3], [m[3] for m in matches[1:]]


def to_jpeg(src: Path, dst: Path, max_dimension: int, quality: int) -> None:
    """Downscale to a deck-sized JPEG. The painted PNGs are ~2.5 MB each; shipped at
    full size the deck would be ~65 MB for a download people take on a phone."""
    subprocess.run(
        ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(quality),
         "-Z", str(max_dimension), str(src), "--out", str(dst)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build(roster_name: str, roster: dict, sources: list, authors_deck: dict,
          candidates: list, args) -> tuple[int, list[str], dict]:
    """Build one roster. Returns (authors included, names not yet painted)."""
    deck_id = roster["deckId"]
    wanted = roster.get("people")
    if wanted is not None:
        known = {e["person"] for e in sources}
        unknown = [p for p in wanted if p not in known]
        if unknown:
            sys.exit(f"error: roster '{roster_name}' names unknown author id(s): "
                     f"{', '.join(unknown)}")
        order = {pid: i for i, pid in enumerate(wanted)}
        entries = sorted((e for e in sources if e["person"] in order),
                         key=lambda e: order[e["person"]])
    else:
        entries = sources

    work = SCRIPT_DIR / ".build_deck" / roster_name / "assets"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    people, missing, claimed, provenance, superseded = [], [], {}, [], []
    for entry in entries:
        painted, beaten = portrait_for(entry, candidates)
        if painted is None:
            missing.append(entry["displayName"])
            continue
        superseded.extend((entry["displayName"], p.name) for p in beaten)
        claimed.setdefault(painted.name, []).append(entry["displayName"])
        provenance.append({
            "person": entry["person"],
            "displayName": entry["displayName"],
            "portrait": painted.name,
            "aiPainted": is_ai_painted(painted),
            "original": entry["original"],
            "license": entry["license"],
            "commonsPage": entry["commonsPage"],
        })
        asset = f"{entry['person']}.jpg"
        to_jpeg(painted, work / asset, args.max_dimension, args.jpeg_quality)
        people.append({
            "id": person_id(deck_id, entry["person"]),
            "displayName": entry["displayName"],
            "relationship": "",
            "about": entry["about"],
            "hint": "",
            "pronunciationText": "",
            "photos": [asset],
            "audio": None,
        })

    if not people:
        sys.exit(f"error: roster '{roster_name}' has no painted portraits — nothing to build.")
    if missing and args.require_all:
        sys.exit(f"error: roster '{roster_name}': {len(missing)} author(s) not yet "
                 f"painted: {', '.join(missing)}")

    # Keep only links whose endpoints both made it in, so a partial deck can't carry a
    # relationship pointing at somebody who isn't there. Endpoints are remapped through
    # `person_id` to match the people above, and the link's own id is namespaced for the
    # same reason they are.
    included = {p["id"] for p in people}
    links = []
    for link in authors_deck.get("links", []):
        remapped = dict(link)
        remapped["id"] = person_id(deck_id, link["id"])
        remapped["from"] = person_id(deck_id, link["from"])
        if "to" in link:
            remapped["to"] = person_id(deck_id, link["to"])
        if "toPet" in link:
            remapped["toPet"] = person_id(deck_id, link["toPet"])
        if remapped["from"] in included and remapped.get("to") in included:
            links.append(remapped)

    manifest = {
        "format": "kennitdeck",
        "version": 1,
        "deck": {
            "id": deck_id,
            "name": roster["name"],
            "description": roster["description"],
            # Published deck: arrives protected from casual editing (Deck.writeLocked).
            # Advisory only — one tap in the app turns it off — but it stops a stray
            # tap deleting a card out of a curated set.
            "writeLocked": True,
            "people": people,
            "pets": [],
            "links": links,
        },
    }

    out = Path(args.out) if args.out else SCRIPT_DIR / roster["outFile"]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=1))
        for person in people:
            for filename in person["photos"]:
                zf.write(work / filename, f"assets/{filename}")

    size_mb = out.stat().st_size / 1_000_000
    total = len(entries)
    print(f"Wrote {out.name}  [{roster_name}]  ({len(people)}/{total} authors, "
          f"{len(links)} links, {size_mb:.1f} MB)")
    # The disclosure record: which portraits are AI-generated and which original each
    # came from. The deck's licence and AI-content claims both rest on this.
    log = SCRIPT_DIR / f"build-log-{roster_name}.json"
    log.write_text(json.dumps(provenance, indent=1) + "\n")

    ai = sum(1 for r in provenance if r["aiPainted"])
    print(f"    {ai} AI-painted, {len(provenance) - ai} original artwork used as-is "
          f"-> {log.name}")
    return len(people), missing, claimed, superseded


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--roster", default="full",
                    help="Which roster in rosters.json to build (default: full).")
    ap.add_argument("--all-rosters", action="store_true",
                    help="Build every roster in rosters.json.")
    ap.add_argument("--out", default=None,
                    help="Override the output path (single-roster builds only).")
    ap.add_argument("--painted-dir", default=str(SCRIPT_DIR / "painted"),
                    help="Where the painted files live. The deck folder itself is "
                         "searched too, so loose files still get picked up.")
    ap.add_argument("--max-dimension", type=int, default=1200)
    ap.add_argument("--jpeg-quality", type=int, default=90)
    ap.add_argument("--require-all", action="store_true",
                    help="Fail unless every author in the roster has a painted portrait.")
    args = ap.parse_args()

    if not SOURCES.exists():
        sys.exit("error: sources.json not found — run extract_originals.py first.")
    if not AUTHORS_MANIFEST.exists():
        sys.exit(f"error: {AUTHORS_MANIFEST} not found — build the Authors deck first.")
    if not ROSTERS.exists():
        sys.exit(f"error: {ROSTERS} not found.")

    rosters = {k: v for k, v in json.loads(ROSTERS.read_text()).items()
               if not k.startswith("_")}
    if args.all_rosters:
        if args.out:
            sys.exit("error: --out applies to a single roster; drop it with --all-rosters.")
        selected = list(rosters)
    else:
        if args.roster not in rosters:
            sys.exit(f"error: unknown roster '{args.roster}'. "
                     f"Available: {', '.join(rosters)}")
        selected = [args.roster]

    sources = json.loads(SOURCES.read_text())
    authors_deck = json.loads(AUTHORS_MANIFEST.read_text())["deck"]
    search_dirs = [Path(args.painted_dir), SCRIPT_DIR]
    candidates = portrait_files(search_dirs)

    outstanding, all_claimed, all_superseded = {}, {}, {}
    for name in selected:
        _, missing, claimed, superseded = build(name, rosters[name], sources,
                                                authors_deck, candidates, args)
        for author, filename in superseded:
            all_superseded.setdefault(filename, author)
        if missing:
            outstanding[name] = missing
        for filename, authors in claimed.items():
            all_claimed.setdefault(filename, set()).update(authors)

    # A painted file matching nobody is the failure mode that hurts: it looks like the
    # work was done, and the deck just quietly ships without that author. Say so loudly.
    # Superseded files still count as "claimed" for the orphan check below — they did
    # match an author, they just lost to a painted version.
    for filename in all_superseded:
        all_claimed.setdefault(filename, set())
    if all_superseded:
        print(f"\nnote: {len(all_superseded)} portrait(s) superseded by a painted "
              f"version — safe to remove from painted/:")
        for filename, author in sorted(all_superseded.items()):
            print(f"  - {filename}  ({author})")

    orphans = [c.name for c in candidates if c.name not in all_claimed]
    if orphans:
        print(f"\nWARNING: {len(orphans)} painted file(s) matched no author — "
              f"check the spelling against sources.json:")
        for filename in orphans:
            print(f"  - {filename}")
    shared = {f: a for f, a in all_claimed.items() if len(a) > 1}
    if shared:
        print("\nWARNING: painted file(s) claimed by more than one author:")
        for filename, authors in shared.items():
            print(f"  - {filename} -> {', '.join(sorted(authors))}")

    for name, missing in outstanding.items():
        print(f"\nNot yet painted for '{name}' ({len(missing)}):")
        for author in missing:
            print(f"  - {author}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
