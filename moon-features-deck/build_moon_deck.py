#!/usr/bin/env python3
"""
Build the Moon features deck: the 90 named features of the Astronomical League's Lunar
observing program, as an image-reveal Kennit deck.

Each card's prompt is the region around one feature as seen from Earth (north up, Mare
Crisium to the right), lit by a low morning Sun so the relief shows, with the feature
ringed. The reveal is a transparent overlay naming it.

Imagery is rendered here from NASA's CGI Moon Kit (NASA's Scientific Visualization Studio,
public domain): the LRO Camera colour mosaic for albedo and the LOLA elevation model for
relief. Nothing is AI-generated. Feature positions and sizes come from the IAU/USGS
Gazetteer of Planetary Nomenclature via lunar-observer's catalogue (a sibling checkout).

Usage:
  uv run --with numpy --with pillow python build_moon_deck.py [--out Moon-Features.kennitdeck] [--size 1000]

Sources (downloaded once into sources/, gitignored):
  https://svs.gsfc.nasa.gov/4720  lroc_color_poles_8k.tif, ldem_16.tif
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
LUNAR = HERE.parent.parent / "lunar-observer"
SOURCES = HERE / "sources"
SVS = "https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a004700/a004720/"
DECK_ID = "moon-features-lunar"
R_KM = 1737.4
Image.MAX_IMAGE_PIXELS = None

LEVEL_TEXT = {"naked-eye": "naked-eye", "binocular": "binocular", "telescope": "telescope"}
TYPE_WORD = {"Crater": "Crater", "Mare": "Mare (lunar sea)", "Oceanus": "Ocean", "Sinus": "Bay", "Lacus": "Lake",
             "Palus": "Marsh", "Mons": "Mountain", "Montes": "Mountain range", "Rima": "Rille", "Rupes": "Scarp",
             "Vallis": "Valley", "Promontorium": "Cape", "Albedo Feature": "Bright swirl"}


# ---- sources -------------------------------------------------------------------------------------
def load_maps():
    for name in ("lroc_color_poles_8k.tif", "ldem_16.tif"):
        if not (SOURCES / name).exists():
            raise SystemExit(f"Missing sources/{name}: download it from {SVS}{name}")
    color = np.asarray(Image.open(SOURCES / "lroc_color_poles_8k.tif").convert("RGB"), dtype=np.float32) / 255.0
    elev = np.asarray(Image.open(SOURCES / "ldem_16.tif"), dtype=np.float32)  # km above 1737.4 km
    return color, elev


def bilinear(img: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Sample an equirectangular map (row 0 = +90 lat, col 0 = -180 lon) at degrees."""
    h, w = img.shape[:2]
    x = ((lon + 180.0) % 360.0) / 360.0 * w - 0.5
    y = (90.0 - lat) / 180.0 * h - 0.5
    x0 = np.floor(x).astype(int); y0 = np.clip(np.floor(y).astype(int), 0, h - 2)
    fx = (x - x0)[..., None] if img.ndim == 3 else x - x0
    fy = np.clip(y - y0, 0, 1)
    fy = fy[..., None] if img.ndim == 3 else fy
    x0 %= w; x1 = (x0 + 1) % w
    a, b, c, d = img[y0, x0], img[y0, x1], img[y0 + 1, x0], img[y0 + 1, x1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


# ---- rendering -----------------------------------------------------------------------------------
def view_window(f: dict) -> tuple[float, float, float]:
    """(centre x, centre y, half-width) in units of the Moon's radius on the Earth-facing disc."""
    lat, lon = math.radians(f["sel_lat"]), math.radians(f["sel_lon"])
    x, y = math.cos(lat) * math.sin(lon), math.sin(lat)
    d = f.get("diameter_km") or 50
    half = min(max(3.0 * d, 260.0), 1150.0) / R_KM   # 520–2300 km across, a few times the feature
    if d > 900:                                      # the biggest seas and the ocean: most of the disc
        half = 1.05
    if half >= 1.0:
        x, y, half = 0.0, 0.0, 1.05
    # Keep the window on the disc where possible.
    lim = max(0.0, 1.05 - half)
    return max(-lim, min(lim, x)), max(-lim, min(lim, y)), half


def render(color, elev, f: dict, size: int):
    """The prompt image (RGB uint8) and the feature's pixel position and ring radius."""
    cx, cy, half = view_window(f)
    xs = cx + np.linspace(-half, half, size)                 # +x toward Mare Crisium (lunar east), drawn to the right
    ys = cy + np.linspace(half, -half, size)                 # +y north, drawn up
    X, Y = np.meshgrid(xs, ys)
    rho2 = X ** 2 + Y ** 2
    on = rho2 < 1.0
    Z = np.sqrt(np.clip(1.0 - rho2, 0, 1))
    lat = np.degrees(np.arcsin(np.clip(Y, -1, 1)))
    lon = np.degrees(np.arctan2(X, Z))
    albedo = bilinear(color, lat, lon)
    # Relief: slopes from the elevation model, exaggerated so km-scale relief reads at this scale.
    dl = 1.0 / 16.0                                          # one ldem sample, degrees
    e = lambda la, lo: bilinear(elev, la, lo)
    coslat = np.clip(np.cos(np.radians(lat)), 0.05, 1)
    km_per_deg = math.pi * R_KM / 180.0
    dzdx = (e(lat, lon + dl) - e(lat, lon - dl)) / (2 * dl * km_per_deg * coslat)
    dzdy = (e(lat + dl, lon) - e(lat - dl, lon)) / (2 * dl * km_per_deg)
    exag = 3.0
    n = np.stack([-dzdx * exag, -dzdy * exag, np.ones_like(dzdx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    # Sun: a morning Sun about 22° above the feature's eastern horizon (selenographic lat 0).
    sun_lon = math.radians(f["sel_lon"] + 68.0)
    la, lo = np.radians(lat), np.radians(lon)
    # Local east, north, up at each point, in Moon-fixed coordinates (x toward Earth, y east, z north).
    east = np.stack([-np.sin(lo), np.cos(lo), np.zeros_like(lo)], -1)
    north = np.stack([-np.sin(la) * np.cos(lo), -np.sin(la) * np.sin(lo), np.cos(la)], -1)
    up = np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)
    S = np.array([math.cos(sun_lon), math.sin(sun_lon), 0.0])
    s_local = np.stack([(east * S).sum(-1), (north * S).sum(-1), (up * S).sum(-1)], -1)
    lam = np.clip((n * s_local).sum(-1), 0, None)
    lit = np.clip(s_local[..., 2] * 6 + 0.5, 0, 1)            # soft terminator
    shade = (0.06 + 1.35 * lam) * lit + 0.015
    rgb = albedo ** 0.9 * shade[..., None]
    grey = rgb.mean(-1, keepdims=True)
    rgb = grey + (rgb - grey) * 0.35                          # the Moon's colour is subtle; keep a hint
    rgb = np.where(on[..., None], rgb, 0.0)
    img = (np.clip(rgb, 0, 1) ** (1 / 1.15) * 255).astype(np.uint8)
    # Feature position in the image.
    flat, flon = math.radians(f["sel_lat"]), math.radians(f["sel_lon"])
    fx, fy = math.cos(flat) * math.sin(flon), math.sin(flat)
    px = (fx - (cx - half)) / (2 * half) * (size - 1)
    py = ((cy + half) - fy) / (2 * half) * (size - 1)
    km_per_px = 2 * half * R_KM / size
    r = min(max(16.0, 0.62 * (f.get("diameter_km") or 30) / km_per_px), 0.2 * size)  # the largest seas: a marker, not an outline
    return img, (px, py), r, km_per_px


def font(size: int):
    for p in ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def draw_ring(img: Image.Image, pos, r: float, f: dict | None = None):
    """A ring around the feature, foreshortened like the feature itself: squeezed along the direction
    toward the disc centre by the cosine of its distance from the centre (a crater near the limb is an oval)."""
    d = ImageDraw.Draw(img)
    w = max(3, round(img.width / 280))
    x, y = pos
    squeeze, ang = 1.0, 0.0
    if f is not None:
        la, lo = math.radians(f["sel_lat"]), math.radians(f["sel_lon"])
        squeeze = max(0.35, math.cos(la) * math.cos(lo))
        ang = math.atan2(-math.sin(la), math.cos(la) * math.sin(lo))   # radial direction on the image (y down)
    pts = []
    for k in range(121):
        t = 2 * math.pi * k / 120
        u, v = r * squeeze * math.cos(t), r * math.sin(t)               # u along the radial direction
        pts.append((x + u * math.cos(ang) - v * math.sin(ang), y + u * math.sin(ang) + v * math.cos(ang)))
    for col, ww in (((0, 0, 0), w + 3), ((255, 204, 51), w)):
        d.line(pts, fill=col, width=ww, joint="curve")


# ---- context: a locator disc and the names of nearby landmarks ------------------------------------
LANDMARK_TYPES = {"Crater", "Mare", "Oceanus", "Sinus", "Lacus", "Palus", "Montes", "Mons", "Vallis", "Rupes", "Promontorium"}


def full_disc(color, size: int) -> Image.Image:
    """The whole Earth-facing disc at full Moon (albedo only): the maria are the beginner's map."""
    xs = np.linspace(-1.02, 1.02, size)
    X, Y = np.meshgrid(xs, -xs)
    rho2 = X ** 2 + Y ** 2
    Z = np.sqrt(np.clip(1.0 - rho2, 0, 1))
    lat = np.degrees(np.arcsin(np.clip(Y, -1, 1)))
    lon = np.degrees(np.arctan2(X, Z))
    a = bilinear(color, lat, lon).mean(-1)
    a = np.clip((a - 0.08) / 0.42, 0, 1) ** 0.8 * (0.55 + 0.45 * Z)   # a little limb darkening
    rgba = np.zeros((size, size, 4), np.uint8)
    rgba[..., :3] = (a[..., None] * 235).astype(np.uint8)
    rgba[..., 3] = np.where(rho2 < 1.0, 255, 0).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def to_px(lat: float, lon: float, cx: float, cy: float, half: float, size: int):
    la, lo = math.radians(lat), math.radians(lon)
    x, y = math.cos(la) * math.sin(lo), math.sin(la)
    return (x - (cx - half)) / (2 * half) * (size - 1), ((cy + half) - y) / (2 * half) * (size - 1)


def inset_box(f: dict, size: int, pos) -> tuple[int, int, int]:
    """(left, top, side) of the locator: in the corner farthest from the feature."""
    side = round(size * 0.27)
    m = round(size * 0.02)
    corners = [(m, m), (size - side - m, m), (m, size - side - m), (size - side - m, size - side - m)]
    x, y = pos
    l, t = max(corners, key=lambda c: (c[0] + side / 2 - x) ** 2 + (c[1] + side / 2 - y) ** 2)
    return l, t, side


def draw_inset(img: Image.Image, disc: Image.Image, box, window):
    l, t, side = box
    cx, cy, half = window
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((l - 3, t - 3, l + side + 3, t + side + 3), radius=10, fill=(12, 12, 14), outline=(90, 90, 96), width=2)
    img.paste(disc.resize((side, side), Image.LANCZOS), (l, t), disc.resize((side, side), Image.LANCZOS))
    k = side / 2.04                                          # disc pixels per Moon radius
    o = l + side / 2, t + side / 2
    bx0, by0 = o[0] + (cx - half) * k, o[1] - (cy + half) * k
    bx1, by1 = o[0] + (cx + half) * k, o[1] - (cy - half) * k
    if bx1 - bx0 < 10:                                       # keep a tiny window visible
        c = ((bx0 + bx1) / 2, (by0 + by1) / 2); bx0, by0, bx1, by1 = c[0] - 5, c[1] - 5, c[0] + 5, c[1] + 5
    for col, w in (((0, 0, 0), 5), ((255, 204, 51), 3)):
        d.rectangle((bx0, by0, bx1, by1), outline=col, width=w)


def first_word(n: str) -> str:
    return n.split()[0].lower()


def draw_landmarks(img: Image.Image, target: dict, window, pos, r: float, avoid, others: list[dict]):
    """Name up to five larger neighbours (never the target, nor anything sharing its name) in small white
    type, so a beginner can find the way from a mare or a big crater they already know."""
    cx, cy, half = window
    size = img.width
    d = ImageDraw.Draw(img)
    fnt = font(max(20, size // 38))
    taken = [(pos[0] - r, pos[1] - r, pos[0] + r, pos[1] + r)]
    if avoid:
        l, t, side = avoid
        taken.append((l - 8, t - 8, l + side + 8, t + side + 8))
    tw0 = first_word(target["name"])
    cands = []
    for o in others:
        g = o.get("gazetteer") or {}
        if o["name"] == target["name"] or g.get("type") not in LANDMARK_TYPES or "sel_lat" not in g:
            continue
        if first_word(o["name"]) == tw0 or first_word(target["name"]) in o["name"].lower():
            continue
        dkm = g.get("diameter_km") or 0
        if g["type"] == "Crater" and dkm < 45:
            continue
        la, lo = math.radians(g["sel_lat"]), math.radians(g["sel_lon"])
        if math.cos(la) * math.cos(lo) < 0.12:
            continue
        x, y = to_px(g["sel_lat"], g["sel_lon"], cx, cy, half, size)
        if not (0.04 * size < x < 0.96 * size and 0.04 * size < y < 0.96 * size):
            continue
        big = g["type"] in ("Mare", "Oceanus")
        cands.append((-(dkm + (5000 if big else 0)), o["name"], x, y))
    placed = 0
    for _, name, x, y in sorted(cands):
        tw, th = d.textbbox((0, 0), name, font=fnt)[2:]
        bb = (x - tw / 2 - 4, y - th / 2 - 4, x + tw / 2 + 4, y + th / 2 + 4)
        if bb[0] < 4 or bb[2] > size - 4 or bb[1] < 4 or bb[3] > size - 4:
            continue
        if any(not (bb[2] < a[0] or bb[0] > a[2] or bb[3] < a[1] or bb[1] > a[3]) for a in taken):
            continue
        d.text((bb[0] + 4, bb[1] + 4), name, font=fnt, fill=(235, 235, 240), stroke_width=3, stroke_fill=(0, 0, 0))
        taken.append(bb)
        placed += 1
        if placed == 5:
            break
    return placed


def label_overlay(size: int, pos, r: float, text: str, avoid=None) -> Image.Image:
    ov = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    fnt = font(max(28, size // 22))
    x, y = pos
    tw, th = d.textbbox((0, 0), text, font=fnt)[2:]
    tx = x + r + 10 if x + r + 10 + tw < size - 8 else x - r - 10 - tw
    ty = min(max(8, y - th / 2), size - th - 8)
    if avoid:                                                # don't print the name over the locator
        l, t, side = avoid
        if tx < l + side + 8 and tx + tw > l - 8 and ty < t + side + 8 and ty + th > t - 8:
            ty = t + side + 12 if t < size / 2 else t - th - 12
    d.text((tx, ty), text, font=fnt, fill=(255, 204, 51, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
    return ov


def webp(img: Image.Image, alpha: bool = False) -> bytes:
    b = io.BytesIO()
    img.save(b, "WEBP", quality=88, method=6, lossless=False, exact=alpha)
    return b.getvalue()


# ---- deck text ------------------------------------------------------------------------------------
def kind_of(f: dict) -> str:
    return TYPE_WORD.get(f.get("type") or "", f.get("type") or "Feature")


def sunrise_day(lon: float) -> float:
    return (7.4 - lon / 12.19) % 29.53


def slug(name: str) -> str:
    s = name.lower().replace("ö", "o").replace("é", "e").replace(".", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def all_features() -> list[dict]:
    return json.loads((LUNAR / "catalog/features.json").read_text())["features"]


def subjects():
    feats = {f["name"]: f for f in json.loads((LUNAR / "catalog/features.json").read_text())["features"]}
    reqs = json.loads((LUNAR / "catalog/requirements/lunar.json").read_text())
    out = {}
    for r in reqs:
        for name in r.get("features", []):
            if name in out:
                continue
            f = feats[name]
            g = f.get("gazetteer") or {}
            if f.get("approximate") or "sel_lat" not in g:
                continue
            out[name] = {**g, "gazetteer_name": g.get("name"), "name": name, "level": r.get("level"), "summary": r.get("summary")}
    return list(out.values())


def about(s: dict) -> str:
    d = s.get("diameter_km")
    size = f", {d:.0f} km" if d else ""
    lat, lon = s["sel_lat"], s["sel_lon"]
    pos = f"{abs(lat):.0f}°{'N' if lat >= 0 else 'S'} {abs(lon):.0f}°{'E' if lon >= 0 else 'W'}"
    sr = sunrise_day(lon)
    best = (f"Best near the terminator: about day {sr:.0f} after new Moon (morning light) "
            f"or day {(sr + 14.8) % 29.5:.0f} (evening).") if (d or 0) < 900 else "Visible whenever it is sunlit."
    lines = [f"{kind_of(s)}{size}, at {pos}. Lunar program, {LEVEL_TEXT.get(s['level'], s['level'])} level.", best]
    if s.get("summary"):
        lines.append(s["summary"])
    return "\n".join(lines)


# ---- build -------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(HERE / "Moon-Features.kennitdeck"))
    ap.add_argument("--size", type=int, default=1000)
    ap.add_argument("--only", help="comma-separated feature names (for a quick look)")
    a = ap.parse_args()
    color, elev = load_maps()
    subs = subjects()
    others = all_features()
    disc = full_disc(color, 600)
    if a.only:
        keep = {x.strip() for x in a.only.split(",")}
        subs = [s for s in subs if s["name"] in keep]
    subs.sort(key=lambda s: (["naked-eye", "binocular", "telescope"].index(s["level"]), s["name"]))
    people, assets, log = [], {}, []
    for s in subs:
        img, pos, r, kmpx = render(color, elev, s, a.size)
        base = Image.fromarray(img, "RGB")
        window = view_window(s)
        box = inset_box(s, a.size, pos) if window[2] < 0.9 else None
        n_land = draw_landmarks(base, s, window, pos, r, box, others)
        draw_ring(base, pos, r, s)
        if box:
            draw_inset(base, disc, box, window)
        sid = slug(s["name"])
        assets[f"{sid}.webp"] = webp(base)
        assets[f"{sid}-name.webp"] = webp(label_overlay(a.size, pos, r, s["name"], box), alpha=True)
        prompt = f"{kind_of(s)} · {LEVEL_TEXT.get(s['level'], s['level'])} level"
        assert s["name"].lower() not in prompt.lower()
        people.append({"id": f"{DECK_ID}-{sid}", "displayName": s["name"], "relationship": prompt,
                       "about": about(s), "photos": [f"{sid}.webp", f"{sid}-name.webp"]})
        log.append({"name": s["name"], "gazetteer_id": s.get("id"), "sel_lat": s["sel_lat"], "sel_lon": s["sel_lon"],
                    "diameter_km": s.get("diameter_km"), "km_per_px": round(kmpx, 2), "landmarks": n_land})
        print(f"{s['name']:28} {len(assets[f'{sid}.webp']) // 1024:4} KB  {kmpx:.2f} km/px")
    manifest = {"format": "kennitdeck", "version": 1, "deck": {
        "id": DECK_ID, "name": "Moon: Lunar Program Features",
        "description": ("The 90 named features of the Astronomical League's Lunar observing program, each ringed on the "
                        "Moon as seen from Earth (north up) under a low morning Sun. Rendered from NASA's CGI Moon Kit "
                        "(LRO colour mosaic and LOLA elevation, NASA Scientific Visualization Studio, public domain); "
                        "positions from the IAU/USGS Gazetteer of Planetary Nomenclature. No AI imagery."),
        "imageReveal": True, "writeLocked": True, "people": people, "links": []}}
    out = Path(a.out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        for name, data in assets.items():
            z.writestr(f"assets/{name}", data)
    (HERE / "build-log.json").write_text(json.dumps({
        "deck": DECK_ID, "subjects": len(people), "size_px": a.size,
        "sources": {"albedo": SVS + "lroc_color_poles_8k.tif", "elevation": SVS + "ldem_16.tif",
                    "credit": "NASA's Scientific Visualization Studio, CGI Moon Kit (svs.gsfc.nasa.gov/4720); public domain",
                    "positions": "IAU/USGS Gazetteer of Planetary Nomenclature via lunar-observer catalog/features.json"},
        "ai_generated": False, "features": log}, indent=1, ensure_ascii=False) + "\n")
    print(f"{out.name}: {len(people)} subjects, {out.stat().st_size / 1e6:.1f} MB, sha256 "
          f"{hashlib.sha256(out.read_bytes()).hexdigest()[:12]}")


if __name__ == "__main__":
    main()
