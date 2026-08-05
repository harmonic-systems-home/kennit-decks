#!/usr/bin/env python3
"""
Check a built `.kennitdeck` against the contract in DECK-FORMAT.md.

Every rule here is one the app actually relies on, so a deck that passes should import
and behave. It is not a substitute for importing it once and looking at it — nothing
here can tell you a prompt gives away its own answer.

Usage:
  python3 validate_deck.py path/to/deck.kennitdeck [more.kennitdeck ...]
  python3 validate_deck.py */*.kennitdeck

Exit status is non-zero if any deck has an error, so it works in a build script.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

LINK_TYPES = {"spouse", "sibling", "parent", "child", "owner", "pet", "related"}
# Formats the app can decode via ImageIO.
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
# Cloudflare Pages refuses files larger than this; R2 or a release asset is needed above.
PAGES_LIMIT = 25 * 1000 * 1000


def check(path: Path) -> tuple[list[str], list[str]]:
    """Returns (errors, warnings). Errors mean it won't work; warnings mean it'll work
    but you probably didn't mean it."""
    errors: list[str] = []
    warnings: list[str] = []

    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        return ([f"not a ZIP — an encrypted KNDECK container can't be checked here"], [])

    names = set(zf.namelist())
    if "manifest.json" not in names:
        return (["no manifest.json at the archive root"], [])

    try:
        manifest = json.loads(zf.read("manifest.json"))
        deck = manifest["deck"]
    except Exception as exc:
        return ([f"manifest.json won't parse: {exc}"], [])

    for field in ("format", "version"):
        if field not in manifest:
            errors.append(f"manifest is missing `{field}` — it won't decode")
    if manifest.get("format") not in (None, "kennitdeck"):
        # Not fatal: the app never checks the value, and the bundled decks predate the
        # rename. Still worth saying, because new decks shouldn't add to that.
        warnings.append(f"format is {manifest['format']!r}; use 'kennitdeck' for new decks")

    for field in ("id", "name"):
        if not deck.get(field):
            errors.append(f"deck.{field} is required")

    people = deck.get("people") or []
    pets = deck.get("pets") or []
    subjects = [("person", p) for p in people] + [("pet", p) for p in pets]

    # Identity: unique within the deck, and namespaced so they can't collide with
    # another deck the same person might hold.
    ids = [s.get("id") for _, s in subjects]
    if len(ids) != len(set(ids)):
        dupes = {i for i in ids if ids.count(i) > 1}
        errors.append(f"duplicate subject ids: {sorted(dupes)}")
    # What matters is that the ids are namespaced to *this* deck, not that the namespace
    # equals the deck id — `auth-` and `us-pres-` are perfectly good distinct namespaces.
    # A short shared prefix means they probably aren't namespaced at all.
    if len(ids) > 1 and all(ids):
        shared = ids[0]
        for i in ids[1:]:
            while not str(i).startswith(shared):
                shared = shared[:-1]
                if not shared:
                    break
            if not shared:
                break
        if len(shared) < 4:
            warnings.append(
                f"subject ids share only {shared!r} as a common prefix — ids are global "
                f"across every deck a user holds, so unnamespaced ones can cross-wire "
                f"another deck's relationships. Prefix them, e.g. '{deck.get('id')}-'")

    # Assets: every referenced file must be there, and be a format the app can decode.
    for kind, s in subjects:
        for filename in (s.get("photos") or []) + ([s["audio"]] if s.get("audio") else []):
            if f"assets/{filename}" not in names:
                errors.append(f"{kind} {s.get('id')}: asset not in the archive: {filename}")
    for filename in (n for n in names if n.startswith("assets/") and not n.endswith("/")):
        suffix = Path(filename).suffix.lower()
        if suffix and suffix not in IMAGE_SUFFIXES and suffix not in {".m4a", ".caf", ".wav", ".mp3"}:
            warnings.append(f"asset {Path(filename).name} has an unrecognised type ({suffix})")

    # Image-reveal decks: photo 1 is the prompt, photo 2 the answer.
    if deck.get("imageReveal"):
        for kind, s in subjects:
            n = len(s.get("photos") or [])
            if n != 2:
                errors.append(f"imageReveal deck: {kind} {s.get('id')} has {n} photos, needs exactly 2")

    # Prompt hygiene — the app enforces this for hand-authored subjects.
    for kind, s in subjects:
        name = (s.get("displayName") or "").strip()
        if not name:
            errors.append(f"{kind} {s.get('id')} has no displayName")
            continue
        for field in ("relationship", "hint"):
            value = s.get(field) or ""
            if name and name.lower() in value.lower():
                errors.append(f"{kind} {s.get('id')}: `{field}` contains the answer ({name!r})")

    # Links: canonical direction only, valid type, endpoints that exist.
    known = set(ids)
    for link in deck.get("links") or []:
        if link.get("type") not in LINK_TYPES:
            errors.append(f"link {link.get('id')}: unknown type {link.get('type')!r}")
        for end in ("from", "to"):
            target = link.get(end) or link.get(f"{end}Pet")
            if target is None:
                errors.append(f"link {link.get('id')}: no `{end}` endpoint")
            elif target not in known:
                errors.append(f"link {link.get('id')}: `{end}` points at unknown id {target!r}")

    # Size. Deck bytes are stored as they arrive, so this is also per-device storage.
    size = path.stat().st_size
    if size > PAGES_LIMIT:
        warnings.append(f"{size/1e6:.1f} MB exceeds Cloudflare Pages' 25 MB per-file limit "
                        f"— serve from R2 or a release asset")
    return errors, warnings


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv[1:]]
    if not paths:
        print(__doc__)
        return 2
    worst = 0
    for path in paths:
        errors, warnings = check(path)
        status = "FAIL" if errors else ("warn" if warnings else " ok ")
        size = path.stat().st_size / 1e6 if path.exists() else 0
        print(f"[{status}] {path.name}  ({size:.1f} MB)")
        for e in errors:
            print(f"         error: {e}")
        for w in warnings:
            print(f"         warn:  {w}")
        worst = max(worst, 1 if errors else 0)
    return worst


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
