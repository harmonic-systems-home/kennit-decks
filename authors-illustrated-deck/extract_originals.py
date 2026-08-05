#!/usr/bin/env python3
"""
Pull the Authors deck's verified public-domain portraits out as individual files.

The illustrated deck is painted from the *same* portraits as `authors-deck`, whose
licensing was already checked when that deck was built — `authors-deck/build-log.json`
records the Wikimedia Commons page and licence for every one, and all 25 are public
domain. So rather than re-fetch and re-verify, this copies those exact bytes out under
their Commons filenames, which is also the name the painted version comes back under.

Each file then goes through the image model one at a time (see README.md for the
prompt), and `build_illustrated_deck.py` packages the results.

Usage:
  python3 authors-illustrated-deck/extract_originals.py
  python3 authors-illustrated-deck/extract_originals.py --force   # re-copy existing

A handful of the deck's portraits are poor *painting* sources even though they're fine
photographs of record — Cassandra Austen's sketch of Jane is unfinished, for instance.
`overrides.json` swaps in a better public-domain image for those, and this script keeps
that swap alive across re-runs (see `apply_overrides`).

Writes:
  originals/<Commons stem>.jpg   one per author, ready to feed through the model
  sources.json                   person id ↔ original file ↔ provenance, for the build
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
# `authors-deck` stays in the app repo: it is bundled into the app, so its build
# inputs live with the thing that ships them. Sibling checkouts by default, the
# same convention states-deck uses to find map-generation-toolset.
DEFAULT_APP_REPO = REPO.parent / "Kennit-App"
AUTHORS_DECK = DEFAULT_APP_REPO / "authors-deck"
BUILD_LOG = AUTHORS_DECK / "build-log.json"
MANIFEST = AUTHORS_DECK / ".build_deck" / "manifest.json"
ASSETS = AUTHORS_DECK / ".build_deck" / "assets"


def commons_stem(source: str) -> str:
    """`File:Mark_Twain_by_AF_Bradley.jpg` → `Mark_Twain_by_AF_Bradley`.

    Keeping the Commons name (rather than the person id, or the UUID the deck stores
    the asset under) means an extracted file, the painted file that comes back, and the
    Commons page it all came from are obviously the same thing months from now.
    """
    name = source.split(":", 1)[1] if source.startswith("File:") else source
    return Path(name).stem


def apply_overrides(entries: list[dict], out_dir: Path) -> list[str]:
    """Point overridden people at their replacement portrait and provenance.

    `sources.json` is regenerated on every run, so a hand-placed replacement in
    `originals/` would silently revert to the authors-deck portrait's provenance without
    this. Returns warnings for any override whose file isn't on disk yet.
    """
    overrides_path = SCRIPT_DIR / "overrides.json"
    if not overrides_path.exists():
        return []
    overrides = {k: v for k, v in json.loads(overrides_path.read_text()).items()
                 if not k.startswith("_")}
    warnings = []
    for entry in entries:
        override = overrides.pop(entry["person"], None)
        if override is None:
            continue
        entry["original"] = override["file"]
        entry["license"] = override["license"]
        entry["commonsPage"] = override["commonsPage"]
        entry["overridden"] = True
        for key in ("derivation", "note"):
            if override.get(key):
                entry[key] = override[key]
        if not (out_dir / override["file"]).exists():
            warnings.append(f"{entry['displayName']}: override file "
                            f"'{override['file']}' not in {out_dir.name}/ — fetch it from "
                            f"{override['commonsPage']} (crop as noted) and re-run.")
    for person in overrides:
        warnings.append(f"override for unknown person id '{person}' — ignored.")
    return warnings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true",
                    help="Overwrite originals that are already extracted.")
    ap.add_argument("--out", default=str(SCRIPT_DIR / "originals"))
    args = ap.parse_args()

    for path in (BUILD_LOG, MANIFEST, ASSETS):
        if not path.exists():
            sys.exit(f"error: {path} not found — build the Authors deck first.")

    log = json.loads(BUILD_LOG.read_text())
    people = {p["id"]: p for p in json.loads(MANIFEST.read_text())["deck"]["people"]}

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    overrides_path = SCRIPT_DIR / "overrides.json"
    overridden = set()
    if overrides_path.exists():
        overridden = {k for k in json.loads(overrides_path.read_text())
                      if not k.startswith("_")}

    entries, skipped, missing = [], 0, []
    for record in log:
        asset = ASSETS / record["asset"]
        if not asset.exists():
            missing.append(record["name"])
            continue
        # Commons stem for the name, the asset's real extension for the bytes.
        dst = out_dir / f"{commons_stem(record['source'])}{asset.suffix}"
        if record["person"] in overridden:
            # Don't extract a portrait we've deliberately replaced — it would sit in
            # originals/ unreferenced, and `painted_for` matches by stem, so a painted
            # file named after it would attach to the wrong source.
            pass
        elif dst.exists() and not args.force:
            skipped += 1
        else:
            shutil.copyfile(asset, dst)

        person = people.get(record["person"], {})
        entries.append({
            "person": record["person"],
            "displayName": record["name"],
            "about": person.get("about", ""),
            "original": dst.name,
            "license": record["license"],
            "commonsPage": record["page"],
        })

    warnings = apply_overrides(entries, out_dir)

    # The provenance travels with the extraction rather than being re-derived at build
    # time: the painted deck's licence story is "painted from this public-domain
    # portrait", and that claim needs the page URL to stand up.
    (SCRIPT_DIR / "sources.json").write_text(json.dumps(entries, indent=1) + "\n")

    print(f"Extracted {len(entries)} portraits → {out_dir}"
          + (f" ({skipped} already present; --force to re-copy)" if skipped else ""))
    if overridden:
        print(f"Overrides applied: {len(overridden)} "
              f"({', '.join(sorted(overridden))})")
    print(f"Wrote {SCRIPT_DIR / 'sources.json'}")
    if missing:
        print(f"MISSING asset for {len(missing)}: {', '.join(missing)}")
    for warning in warnings:
        print(f"WARNING: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
