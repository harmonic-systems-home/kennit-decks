#!/usr/bin/env python3
"""
Publish built decks as GitHub Releases and regenerate `decks.json`.

Implements the contract in PUBLISHING.md. One release per deck at a fixed tag
`deck-<slug>`, updated in place, holding exactly one asset `<slug>.kennitdeck` — which
makes the download URL deterministic, so kennit.app resolves a deck with a plain fetch
rather than a GitHub API call.

Usage:
  python3 publish_decks.py <deck.kennitdeck> [more…]
  python3 publish_decks.py --all
  python3 publish_decks.py --all --dry-run

Requires `gh`, authenticated with repo scope. Commit the regenerated decks.json after.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path

import validate_deck

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "decks.json"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# Not a limit the proxy imposes — deck bytes are also what every device stores and syncs
# through CloudKit, so the cap is a product decision rather than a hosting one.
DEFAULT_MAX_BYTES = 25 * 1000 * 1000


def gh(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=check)


def repo_slug() -> str:
    return gh("repo", "view", "--json", "nameWithOwner",
              "-q", ".nameWithOwner").stdout.strip()


PREVIEW_COUNT = 3
PREVIEW_WIDTH = 480
PREVIEW_QUALITY = 80


def pixel_width(path: Path) -> int | None:
    """Width via `sips`, which reads every format a deck may contain (ImageIO)."""
    out = subprocess.run(["sips", "-g", "pixelWidth", str(path)],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        if "pixelWidth:" in line:
            return int(line.split(":")[1].strip())
    return None


def build_previews(deck_path: Path, out_dir: Path) -> list[dict]:
    """A few sample cards, so the download page can show a deck instead of describing it.

    Takes each subject's FIRST photo — on an image-reveal deck that's the prompt, never
    the answer — and spreads the picks across the roster rather than taking the first
    few, since rosters are usually ordered and the opening entries look alike.
    """
    with zipfile.ZipFile(deck_path) as zf:
        deck = json.loads(zf.read("manifest.json"))["deck"]
        subjects = [s for s in (deck.get("people") or []) + (deck.get("pets") or [])
                    if (s.get("photos") or [])]
        if not subjects:
            return []
        step = max(1, len(subjects) // PREVIEW_COUNT)
        picks = subjects[::step][:PREVIEW_COUNT]

        previews = []
        for i, subject in enumerate(picks, 1):
            asset = subject["photos"][0]
            try:
                raw = zf.read(f"assets/{asset}")
            except KeyError:
                continue
            src = out_dir / f"src-{i}{Path(asset).suffix}"
            src.write_bytes(raw)
            dest = out_dir / f"preview-{i}.webp"

            cmd = ["cwebp", "-quiet", "-q", str(PREVIEW_QUALITY), "-m", "6",
                   "-metadata", "none"]
            width = pixel_width(src)
            # Only ever shrink. Enlarging a small portrait to hit a nominal width makes a
            # bigger, worse file — the same trap that inflated three Authors portraits.
            if width and width > PREVIEW_WIDTH:
                cmd += ["-resize", str(PREVIEW_WIDTH), "0"]
            cmd += [str(src), "-o", str(dest)]
            subprocess.run(cmd, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not dest.exists() or dest.stat().st_size == 0:
                raise RuntimeError(f"cwebp produced no preview for {asset}")
            previews.append({"file": dest.name, "name": subject.get("displayName", "")})
        return previews


def read_deck(path: Path) -> dict:
    """Everything decks.json records about a deck, read from the deck itself.

    Derived rather than hand-written so the index cannot describe something other than
    the bytes actually being served.
    """
    with zipfile.ZipFile(path) as zf:
        deck = json.loads(zf.read("manifest.json"))["deck"]
    data = path.read_bytes()
    return {
        "slug": deck["id"],
        "title": deck.get("name", ""),
        "description": deck.get("description", ""),
        "subjects": len(deck.get("people") or []) + len(deck.get("pets") or []),
        "imageReveal": bool(deck.get("imageReveal")),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "updated": date.today().isoformat(),
    }


def preflight(path: Path, max_bytes: int) -> dict:
    """Validate a deck and return its index entry, or exit explaining why not."""
    errors, warnings = validate_deck.check(path)
    for w in warnings:
        print(f"    warn:  {w}")
    if errors:
        for e in errors:
            print(f"    error: {e}")
        raise SystemExit(f"{path.name} does not satisfy DECK-FORMAT.md — not published.")

    entry = read_deck(path)
    if not SLUG_RE.match(entry["slug"]):
        raise SystemExit(f"{path.name}: deck id {entry['slug']!r} is not a usable slug "
                         f"(needs {SLUG_RE.pattern}) — it becomes part of the public URL.")
    if entry["bytes"] > max_bytes:
        raise SystemExit(
            f"{path.name}: {entry['bytes']/1e6:.1f} MB exceeds the {max_bytes/1e6:.0f} MB "
            f"cap. Deck bytes are also per-device storage and CloudKit sync volume — "
            f"re-encode, or raise --max-bytes deliberately.")
    return entry


def publish(path: Path, entry: dict, dry_run: bool) -> None:
    """Create or update the deck's release, then replace its single asset."""
    tag = f"deck-{entry['slug']}"
    filename = f"{entry['slug']}.kennitdeck"
    if dry_run:
        print(f"    would publish {filename} to release {tag}")
        return

    # The asset name is part of the contract's URL, so it must be uploaded under the slug
    # even when the built file is called something else (US-State-Maps.kennitdeck ->
    # us-states-maps.kennitdeck). Stage that rename in a temp directory rather than
    # beside the source: macOS is case-insensitive, so `Authors-Illustrated.kennitdeck`
    # and `authors-illustrated.kennitdeck` are one file while Python's Path comparison
    # says they're two — which is precisely how an earlier version of this deleted the
    # deck it had just uploaded. Nothing here writes into the deck's own directory.
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp) / filename
        shutil.copyfile(path, staged)
        previews = build_previews(path, Path(tmp))

        if gh("release", "view", tag, check=False).returncode != 0:
            gh("release", "create", tag,
               "--title", f"{entry['title']} deck",
               "--notes", f"{entry['description']}\n\n"
                          f"Served at https://kennit.app/decks/{entry['slug']}.kennitdeck")
            print(f"    created release {tag}")
        # --clobber replaces the asset in place; the tag is deliberately not versioned.
        uploads = [str(staged)] + [str(Path(tmp) / p["file"]) for p in previews]
        gh("release", "upload", tag, *uploads, "--clobber")
        print(f"    uploaded {filename} ({entry['bytes']/1e6:.1f} MB) to {tag}"
              + (f" + {len(previews)} preview(s)" if previews else ""))
        entry["previews"] = previews


def write_index(entries: list[dict], repo: str, dry_run: bool) -> None:
    """Merge new entries into decks.json, preserving hand-written disclosures."""
    old = {}
    if INDEX.exists():
        old = {d["slug"]: d for d in json.loads(INDEX.read_text())["decks"]}

    for entry in entries:
        previous = old.get(entry["slug"], {})
        # Hand-written fields. Everything else is read out of the built deck, but these
        # are editorial and can't be derived: `disclosure` because DECK-FORMAT.md requires
        # AI-generated imagery to be disclosed, `builtIn` because whether a deck ships
        # inside the app is a fact about the app, not about the file. Never clobber them.
        for field in ("disclosure", "builtIn"):
            if field in previous:
                entry[field] = previous[field]
        # An unchanged deck keeps its original publication date.
        if previous.get("sha256") == entry["sha256"]:
            entry["updated"] = previous.get("updated", entry["updated"])
        old[entry["slug"]] = entry

    index = {"version": 1, "repo": repo,
             "decks": [old[k] for k in sorted(old)]}
    text = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
    if dry_run:
        print(f"\n--- decks.json (dry run, not written) ---\n{text}")
        return
    INDEX.write_text(text, encoding="utf-8")
    print(f"\nWrote {INDEX.name} — {len(index['decks'])} deck(s). Commit it to publish "
          f"the list; the assets are already live.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish decks to GitHub Releases for kennit.app")
    ap.add_argument("decks", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every built *.kennitdeck in the repo")
    ap.add_argument("--dry-run", action="store_true", help="validate and report, change nothing")
    ap.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    args = ap.parse_args()

    paths = sorted(ROOT.glob("*/*.kennitdeck")) if args.all else args.decks
    if not paths:
        raise SystemExit("Nothing to publish. Pass deck paths or --all "
                         "(built decks are gitignored — build them first).")

    repo = repo_slug()
    entries = []
    for path in paths:
        if not path.exists():
            raise SystemExit(f"No such deck: {path}")
        print(f"{path.name}")
        entry = preflight(path, args.max_bytes)
        print(f"    {entry['slug']}  {entry['subjects']} subjects  "
              f"{entry['bytes']/1e6:.1f} MB  sha256:{entry['sha256'][:12]}…")
        publish(path, entry, args.dry_run)
        entries.append(entry)

    write_index(entries, repo, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
