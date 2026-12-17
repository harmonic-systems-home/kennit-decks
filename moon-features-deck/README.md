# Moon: Lunar Program Features (image-reveal)

The 90 named features of the Astronomical League's **Lunar** observing program, as a Kennit
image-reveal deck: learn to recognise each one before looking for it at the eyepiece.

- **Prompt:** the region around the feature as seen from Earth (north up, Mare Crisium to the
  right), under a low morning Sun so the relief shows, with the feature ringed. The ring is
  foreshortened like the feature, so a crater near the limb gets an oval. For context, up to five
  larger neighbours (maria, big craters, ranges; never the answer or anything sharing its name) are
  named in small white type, and a full-Moon locator in the corner boxes where the view sits on the disc.
- **Reveal:** a transparent overlay with the name (the app composites it over the prompt).
- **Card text:** the kind of feature and its program level (naked-eye, binocular, telescope) as the
  prompt; size, position, the lunar day it is best seen near the terminator, and the program's own
  summary on the answer.

Ids are `moon-features-lunar-<name>` and are frozen once published.

## Sources and licence

Rendered by [`build_moon_deck.py`](build_moon_deck.py) — no AI imagery:

- **Albedo:** LRO Camera colour mosaic, and **relief:** LOLA elevation model, both from NASA's
  [CGI Moon Kit](https://svs.gsfc.nasa.gov/4720) (NASA's Scientific Visualization Studio; public domain).
- **Positions and sizes:** IAU/USGS Gazetteer of Planetary Nomenclature, through the catalogue in
  [lunar-observer](https://github.com/harmonic-systems-home/lunar-observer) (`catalog/features.json`,
  `catalog/requirements/lunar.json`), a sibling checkout.

`build-log.json` records the source URLs and, per feature, the Gazetteer id, position, size and scale.

## Building

```
# once: the two NASA maps into sources/ (gitignored; ~117 MB)
B=https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a004700/a004720
curl -fLo sources/lroc_color_poles_8k.tif $B/lroc_color_poles_8k.tif
curl -fLo sources/ldem_16.tif $B/ldem_16.tif

uv run --with numpy --with pillow python build_moon_deck.py        # -> Moon-Features.kennitdeck (~12 MB)
python3 ../validate_deck.py Moon-Features.kennitdeck
```

`--only "Copernicus,Plato"` renders a few cards for a quick look; `--size` sets the image size (default 1000 px).
