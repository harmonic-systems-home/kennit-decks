#!/usr/bin/env python3
"""
Build the US-States image-reveal deck from the map-generation-toolset.

Re-runnable: as `maptool` evolves, re-run this to regenerate all maps and repackage
a fresh `.kennitdeck`. For each of the 50 states it renders TWO maps with maptool:

  * prompt  — clean relief map, no capital, no legend, no state label (guess it)
  * reveal  — same map WITH the capital starred and the legend cartouche

then packages a `.kennitdeck` flagged `imageReveal: true`, where each subject is a
state (displayName = state name) with [prompt, reveal] as its two photos. In the app,
the first photo is shown as the prompt and the second on reveal (PRD §5.2 variant).

Usage:
  python3 states-deck/build_states_deck.py
  python3 states-deck/build_states_deck.py --skip-existing   # don't re-render maps already present
  python3 states-deck/build_states_deck.py --only OH,CA      # subset (debugging)
  python3 states-deck/build_states_deck.py --width 1600 --jpeg-quality 90

Constant maptool flags (`BASE_FLAGS` — every render, prompt and reveal alike):
  --country US          every subject is a US state
  --style relief        shaded relief + hypsometric colour ramp
  --context             draw and label the surrounding states/provinces
  --exaggeration 10     vertical exaggeration; most states are too low-relief to
                        read at 1x
  --view-pad 0.15       margin around the state as a fraction of its span. This is
                        the room the --context labels get placed in: at the 0.02
                        default they have nowhere to go and get dropped.

Varying per render:
  --subdivision CODE    the state
  --bathymetry          ocean-coastal states only (`COASTAL`). It renders the sea
                        floor, but it also pins the colour ramp's floor to sea
                        level — which on a landlocked state just washes the
                        terrain out, so those render without it.
  --capital, --cities 3 reveal map only (`REVEAL_FLAGS`). Both name places, and a
                        place name identifies the state outright, so neither may
                        appear on the prompt.
  --width / --font-scale / --out / --quiet

Requires: the `maptool` conda env (GDAL stack), `cwebp` (libwebp), and macOS `sips`
(for image dimensions). The map
generator lives in the sibling repo `map-generation-toolset`. `exiftool` is optional
— without it the assets simply go out without the Kennit credit (see `stamp_credit`).
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
DEFAULT_TOOLSET = REPO.parent / "map-generation-toolset"
DEFAULT_MAPTOOL_BIN = Path("/opt/homebrew/Caskroom/miniforge/base/envs/maptool/bin")

# (USPS code, state name, capital). maptool stars the capital itself via --capital;
# we also put it in `about` so the reveal teaches the capital name.
STATES = [
    ("AL", "Alabama", "Montgomery"), ("AK", "Alaska", "Juneau"),
    ("AZ", "Arizona", "Phoenix"), ("AR", "Arkansas", "Little Rock"),
    ("CA", "California", "Sacramento"), ("CO", "Colorado", "Denver"),
    ("CT", "Connecticut", "Hartford"), ("DE", "Delaware", "Dover"),
    ("FL", "Florida", "Tallahassee"), ("GA", "Georgia", "Atlanta"),
    ("HI", "Hawaii", "Honolulu"), ("ID", "Idaho", "Boise"),
    ("IL", "Illinois", "Springfield"), ("IN", "Indiana", "Indianapolis"),
    ("IA", "Iowa", "Des Moines"), ("KS", "Kansas", "Topeka"),
    ("KY", "Kentucky", "Frankfort"), ("LA", "Louisiana", "Baton Rouge"),
    ("ME", "Maine", "Augusta"), ("MD", "Maryland", "Annapolis"),
    ("MA", "Massachusetts", "Boston"), ("MI", "Michigan", "Lansing"),
    ("MN", "Minnesota", "Saint Paul"), ("MS", "Mississippi", "Jackson"),
    ("MO", "Missouri", "Jefferson City"), ("MT", "Montana", "Helena"),
    ("NE", "Nebraska", "Lincoln"), ("NV", "Nevada", "Carson City"),
    ("NH", "New Hampshire", "Concord"), ("NJ", "New Jersey", "Trenton"),
    ("NM", "New Mexico", "Santa Fe"), ("NY", "New York", "Albany"),
    ("NC", "North Carolina", "Raleigh"), ("ND", "North Dakota", "Bismarck"),
    ("OH", "Ohio", "Columbus"), ("OK", "Oklahoma", "Oklahoma City"),
    ("OR", "Oregon", "Salem"), ("PA", "Pennsylvania", "Harrisburg"),
    ("RI", "Rhode Island", "Providence"), ("SC", "South Carolina", "Columbia"),
    ("SD", "South Dakota", "Pierre"), ("TN", "Tennessee", "Nashville"),
    ("TX", "Texas", "Austin"), ("UT", "Utah", "Salt Lake City"),
    ("VT", "Vermont", "Montpelier"), ("VA", "Virginia", "Richmond"),
    ("WA", "Washington", "Olympia"), ("WV", "West Virginia", "Charleston"),
    ("WI", "Wisconsin", "Madison"), ("WY", "Wyoming", "Cheyenne"),
]

# Shared maptool flags for both prompt and reveal; see the module docstring for what
# each one is doing. The reveal adds --capital, coastal states add --bathymetry.
# Tuned for legibility at the app's display size: no counties (too cluttered at this
# size), no legend (the app overlays the state name), larger fonts.
BASE_FLAGS = ["--country", "US", "--style", "relief", "--context",
              "--exaggeration", "10", "--view-pad", "0.15"]

# Reveal-only. `--cities` names the largest cities, and a city name gives the state
# away outright — "Columbus" or "Cleveland" on a map you're meant to guess is the
# answer, not a clue. Same reason `--capital` is reveal-only.
REVEAL_FLAGS = ["--capital", "--cities", "3"]

# States with an ocean coastline — the only ones that get --bathymetry, which draws
# the sea floor offshore. It's a real cost elsewhere: it also forces the land colour
# ramp to start at sea level, so a landlocked state's actual elevation range (Ohio:
# ~170–500 m) occupies a thin slice of the ramp and renders as flat green. Great
# Lakes shores are deliberately absent — a lake isn't sea floor.
COASTAL = {"AK", "AL", "CA", "CT", "DE", "FL", "GA", "HI", "LA", "MA", "MD",
           "ME", "MS", "NC", "NH", "NJ", "NY", "OR", "RI", "SC", "TX", "VA", "WA"}

# Stamped into every asset's XMP by `stamp_credit`. Non-printing by design.
CREDIT_LONG = "Built for Kennit (com.popperbiz.kennit)"


def resolve_maptool_bin(arg: str | None) -> str | None:
    """Return a directory to prepend to PATH so `maptool` + GDAL tools resolve."""
    if arg:
        return arg
    if shutil.which("maptool"):
        return None  # already on PATH (env active)
    if (DEFAULT_MAPTOOL_BIN / "maptool").exists():
        return str(DEFAULT_MAPTOOL_BIN)
    sys.exit("error: `maptool` not found. Activate the maptool conda env or pass "
             "--maptool-bin <env>/bin.")


def run_maptool(args, code: str, out_png: Path, reveal: bool, env, toolset: Path,
                extra: list[str], attempts: int = 4) -> bool:
    """Render one map, retrying on the maptool/GDAL flakiness that occasionally
    leaves an intermediate tile missing. Returns True on success."""
    cmd = ["maptool", *BASE_FLAGS, *extra, "--subdivision", code,
           "--width", str(args.width), "--font-scale", str(args.font_scale),
           "--out", str(out_png), "--quiet"]
    if code in COASTAL:
        cmd += ["--bathymetry"]
    if reveal:
        cmd += REVEAL_FLAGS
    last_err = ""
    for attempt in range(1, attempts + 1):
        proc = subprocess.run(cmd, cwd=str(toolset), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if proc.returncode == 0 and out_png.exists():
            return True
        last_err = (proc.stderr or "").strip().splitlines()[-1:] or [""]
        print(f"    attempt {attempt}/{attempts} failed: {last_err[0][:120]}", flush=True)
    return False


def image_size(path: Path) -> tuple[int, int]:
    """Pixel dimensions, via sips — the interpreter this script runs under has no Pillow."""
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
                         capture_output=True, text=True, check=True).stdout
    dims = {}
    for line in out.splitlines():
        key, _, value = line.strip().partition(":")
        if key in ("pixelWidth", "pixelHeight"):
            dims[key] = int(value)
    return dims["pixelWidth"], dims["pixelHeight"]


def place_asset(src_png: Path, dst: Path, fmt: str, quality: int, max_dimension: int):
    """Encode one rendered map into the deck's asset format, once, from the PNG master.

    WebP by default. Relief shading is smooth gradient, which is precisely what JPEG
    bands on and what WebP handles well — and at matched fidelity it comes out ~20%
    smaller besides. The old path was PNG -> `sips` JPEG, which both added a lossy
    generation and wrote unoptimised baseline JPEGs at roughly double the needed size.

    Deck size isn't only download size: `DeckImporter` stores asset bytes exactly as they
    arrive, so this is also what every subject costs on device and through CloudKit.
    """
    if fmt == "png":
        shutil.copyfile(src_png, dst)
        return

    width, height = image_size(src_png)
    if fmt == "webp":
        cmd = ["cwebp", "-quiet", "-q", str(quality), "-m", "6"]
        if max(width, height) > max_dimension:
            # cwebp takes explicit dimensions; a 0 means "keep the aspect ratio".
            cmd += ["-resize"] + (["0", str(max_dimension)] if height >= width
                                  else [str(max_dimension), "0"])
        cmd += [str(src_png), "-o", str(dst)]
    else:
        cmd = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(quality)]
        if max(width, height) > max_dimension:
            cmd += ["-Z", str(max_dimension)]
        cmd += [str(src_png), "--out", str(dst)]

    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # `sips` exits 0 and writes nothing when asked for a format it can't encode (webp,
    # for one). Check rather than discover it as a deck full of missing assets.
    if not dst.exists() or dst.stat().st_size == 0:
        raise RuntimeError(f"{cmd[0]} produced no output for {src_png.name}")


def stamp_credit(dst: Path, env) -> None:
    """Record, in the asset's metadata only, that this map was built for Kennit.

    Deliberately *non-printing*: maptool draws no attribution on the pixels and this
    adds none, so the map still reads as a clean map. It rides in the standard credit
    fields (IPTC + XMP) alongside the provenance maptool already writes, so an image
    lifted out of a `.kennitdeck` still says where it came from.

    Note this marks the *distributed file*, not what the app stores: `DeckImporter`
    strips all metadata on import, so the credit is gone from the in-app copy by
    design — the sanitizer can't whitelist a field without reopening the EXIF/GPS
    hole it exists to close.
    """
    # XMP only. IPTC isn't a WebP container, and exiftool drops the field *silently* —
    # it still reports success — so writing it would mean the credit quietly depended on
    # the asset format. The XMP fields carry the full string on every format we emit.
    subprocess.run(["exiftool", "-overwrite_original", "-q", "-q",
                    f"-XMP-photoshop:Credit={CREDIT_LONG}",
                    f"-XMP-dc:Publisher={CREDIT_LONG}",
                    str(dst)],
                   check=False, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--toolset", default=str(DEFAULT_TOOLSET),
                    help="Path to the map-generation-toolset repo.")
    ap.add_argument("--maptool-bin", default=None,
                    help="Dir containing the maptool/GDAL binaries (the conda env bin).")
    ap.add_argument("--out", default=str(SCRIPT_DIR / "US-State-Maps.kennitdeck"))
    ap.add_argument("--maps-dir", default=str(SCRIPT_DIR / ".build_maps"))
    ap.add_argument("--width", type=int, default=1400,
                    help="maptool render width in px (~matches the app's review-card "
                         "display at retina).")
    ap.add_argument("--font-scale", type=float, default=3.0,
                    help="maptool text scale; 3 ≈ legible at the app's display size. "
                         "Above ~3 the labels' backdrops outgrow the --view-pad "
                         "margin and maptool drops the context labels rather than "
                         "clipping them (at 4.0 Ohio keeps 1 neighbour of 6).")
    ap.add_argument("--pace", type=float, default=0.6,
                    help="Seconds to wait between renders (eases maptool's flaky "
                         "GDAL passes under rapid back-to-back load).")
    ap.add_argument("--format", choices=["webp", "jpeg", "png"], default="webp",
                    help="Asset format. webp = best size at a given fidelity and no "
                         "gradient banding (needs cwebp); jpeg = fallback; png = "
                         "lossless and far larger.")
    ap.add_argument("--quality", type=int, default=90,
                    help="Encoder quality. 90 (webp) is visually indistinguishable from "
                         "the lossless render on the map labels.")
    ap.add_argument("--max-dimension", type=int, default=1200,
                    help="Cap on the longest side of a deck asset. The review card never "
                         "shows more than this, and the app stores deck photos at the "
                         "size they arrive.")
    ap.add_argument("--extra", default="",
                    help="Extra maptool flags appended to every render, e.g. "
                         "--extra \"--font-scale 1.6\" once the generator supports it.")
    ap.add_argument("--skip-existing", action="store_true",
                    help="Skip rendering a map if its PNG already exists.")
    ap.add_argument("--only", default=None, help="Comma-separated state codes (subset).")
    args = ap.parse_args()

    toolset = Path(args.toolset).resolve()
    if not (toolset / "maptool").exists():
        sys.exit(f"error: maptool toolset not found at {toolset}")

    env = os.environ.copy()
    bin_dir = resolve_maptool_bin(args.maptool_bin)
    if bin_dir:
        env["PATH"] = bin_dir + os.pathsep + env["PATH"]

    extra = shlex.split(args.extra)
    only = {c.strip().upper() for c in args.only.split(",")} if args.only else None
    states = [s for s in STATES if (only is None or s[0] in only)]

    maps_dir = Path(args.maps_dir)
    maps_dir.mkdir(parents=True, exist_ok=True)

    # 1. Render maps (prompt + reveal) for each state. A persistent failure on one
    #    map skips that state and is reported at the end (re-run with --skip-existing
    #    to fill gaps) rather than aborting the whole batch.
    failed = []
    for i, (code, name, _cap) in enumerate(states, 1):
        for reveal in (False, True):
            png = maps_dir / f"{code}_{'reveal' if reveal else 'prompt'}.png"
            if args.skip_existing and png.exists():
                continue
            kind = "reveal" if reveal else "prompt"
            print(f"[{i}/{len(states)}] {name} {kind} …", flush=True)
            if not run_maptool(args, code, png, reveal, env, toolset, extra):
                failed.append(f"{code} {kind}")
            time.sleep(args.pace)

    # 2. Convert to JPEG and assemble the manifest — only for states that have BOTH
    #    maps on disk.
    work = maps_dir / "assets"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()

    ext = {"webp": "webp", "jpeg": "jpg", "png": "png"}[args.format]
    # exiftool is optional; say so once rather than per asset.
    can_credit = shutil.which("exiftool", path=env.get("PATH")) is not None
    if not can_credit:
        print("note: exiftool not found — assets will go out without the Kennit "
              "credit in their metadata.", flush=True)
    people = []
    skipped = []
    for code, name, cap in states:
        prompt_png = maps_dir / f"{code}_prompt.png"
        reveal_png = maps_dir / f"{code}_reveal.png"
        if not (prompt_png.exists() and reveal_png.exists()):
            skipped.append(name)
            continue
        prompt_out = f"{code}_prompt.{ext}"
        reveal_out = f"{code}_reveal.{ext}"
        place_asset(prompt_png, work / prompt_out, args.format, args.quality,
                    args.max_dimension)
        place_asset(reveal_png, work / reveal_out, args.format, args.quality,
                    args.max_dimension)
        if can_credit:
            stamp_credit(work / prompt_out, env)
            stamp_credit(work / reveal_out, env)
        people.append({
            "id": f"state-{code.lower()}",
            "displayName": name,
            "relationship": "",
            "about": f"Capital: {cap}.",
            "hint": "",
            "pronunciationText": "",
            "photos": [prompt_out, reveal_out],
            "audio": None,
        })

    manifest = {
        "format": "kennitdeck",
        "version": 1,
        "deck": {
            "id": "us-states-maps",
            "name": "US States",
            "description": "Guess the state from its relief map; reveal shows the "
                           "capital and legend.",
            "imageReveal": True,
            # Published deck: arrives protected from casual editing (Deck.writeLocked).
            # Advisory only — one tap in the app turns it off — but it stops a stray
            # tap deleting a card out of a curated set.
            "writeLocked": True,
            "people": people,
            "pets": [],
            "links": [],
        },
    }

    out = Path(args.out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=1))
        for person in people:
            for fn in person["photos"]:
                zf.write(work / fn, f"assets/{fn}")

    size_mb = out.stat().st_size / 1_000_000
    print(f"\nWrote {out}  ({len(people)} states, {size_mb:.1f} MB)")
    if skipped:
        print(f"SKIPPED {len(skipped)} state(s) missing a map: {', '.join(skipped)}")
        print("  → re-run with --skip-existing to retry just those.")


if __name__ == "__main__":
    main()
