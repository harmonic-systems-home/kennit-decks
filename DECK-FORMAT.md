# Building a Kennit deck

Two halves: **the contract**, which the app enforces and a deck must satisfy, and
**the recommendations**, which it doesn't but which are the difference between a deck
that works and one that's good.

The contract is defined by `DeckManifest.swift` and `DeckImporter.swift` in the app
repo. Where this document and that code disagree, the code is right and this is a bug.

---

# The contract

## The file

A `.kennitdeck` is a **ZIP** containing:

```
manifest.json          required, exactly this name, at the root
assets/                every image and audio file the manifest names
```

Assets are looked up as `assets/<the name in the manifest>`, so manifest filenames
are bare (`twain.webp`), not paths. Stored and deflated entries both work.

It may instead be a `KNDECK` envelope — an encrypted container wrapping that same ZIP.
The app writes those on export when you choose a protection level; you don't need to
produce one. A plain ZIP imports fine.

## manifest.json

```jsonc
{
  "format": "kennitdeck",     // required to be present; see below
  "version": 1,               // required to be present
  "deck": {
    "id": "us-states-maps",   // required, stable — see Identity below
    "name": "US States",      // required
    "description": "…",       // optional
    "imageReveal": false,     // optional, default false
    "writeLocked": false,     // optional, default false
    "people": [ … ],          // required (may be empty)
    "pets":   [ … ],          // optional
    "links":  [ … ]           // required (may be empty)
  }
}
```

Both `format` and `version` must be present or the manifest won't decode, but **neither
value is checked**. Use `"kennitdeck"` and `1` for anything new. You will also see
`"namesdeck"` in the wild — the app's two bundled decks predate the NameRecall→Kennit
rename and still say it, which is why the value can't simply start being validated.

**Person**

| field | required | notes |
|---|---|---|
| `id` | ✅ | stable; see Identity |
| `displayName` | ✅ | the answer — the thing being learned |
| `relationship` | | the prompt. Must not contain the name |
| `about` | | shared note; shown on the answer |
| `hint` | | optional recall aid. Must not be the name |
| `pronunciationText` | | respelling, e.g. `ni-TEEN` |
| `birthday` | | date-only ISO, `yyyy-MM-dd` |
| `photos` | | array of asset filenames, in display order |
| `audio` | | one asset filename |

**Pet** — same, plus `species` and `quizzable` (default `false`; only quizzable pets
become review cards).

**Link** — `id`, `type`, one of `from`/`fromPet`, one of `to`/`toPet`, optional `label`.

`type` is one of `spouse`, `sibling`, `parent`, `child`, `owner`, `pet`, `related`.
Give the **canonical direction only** — the importer derives the inverse itself, so a
`parent` link produces the matching `child` on the other subject. Supplying both
creates duplicates. `related` is the generic type and uses `label`.

## Identity

Ids are strings, mapped to UUIDs on import: a real UUID string is kept as-is, anything
else is hashed to a deterministic UUIDv5. The same id therefore always yields the same
subject, which is what lets a deck be re-imported as an update rather than a duplicate.

**Ids must be unique across every deck a person might hold, not just within yours.**
The hash has no deck component, and the app resolves a relationship endpoint by
scanning every subject in the store — so two decks sharing `auth-twain` can cross-wire
each other's relationships. Prefix with your deck: `authors-illustrated-auth-twain`.

This applies between *your own* decks too. If you publish a full deck and a subset,
they are two decks, and someone will install both.

## What the app enforces

- Every filename in `photos`/`audio` must exist under `assets/`, or that photo is
  silently absent
- `imageReveal` decks show `photos[0]` as the prompt and `photos[1]` on reveal, so
  those subjects need **exactly two photos, in that order**
- Images must decode via ImageIO: **JPEG, PNG, WebP, HEIC**
- **Image metadata is stripped on import.** EXIF, GPS, XMP and IPTC are removed from
  JPEG and WebP before storage. Anything you put there travels with the *file* but does
  not survive into the app, so never depend on it at runtime

---

# Recommendations

## Deck size matters three times over

Imported photos are stored **exactly as they arrive** — the app does not re-encode or
downscale them. So the number below is simultaneously the download, the space it takes
on every device, and what syncs through iCloud.

**Start by looking at what you already have.** Re-encoding is a tool, not a step you owe
every image, and reaching for it blind can make a deck bigger. Two questions decide it:

1. **Is the source larger than 1200px?** If so it needs downscaling, and you should
   encode. This is the common case and where the wins are.
2. **Do you have a lossless master, or only someone else's compressed file?** With a
   master, encode freely. With an already-compressed original that needs no downscale,
   **encode, compare, and keep the smaller** — see below.

Where the source *is* a lossless master, the answer is **WebP, quality 90, longest side
1200px.** Measured on the states deck:

| | deck size |
|---|---|
| `sips` JPEG q92, ~1550px *(the old pipeline)* | 51 MB |
| WebP q90, 1200px | **13.6 MB** |

Most of that gain wasn't the format — it was encoding **once, from a lossless master**.
The old path rendered PNG then converted with `sips`, which adds a lossy generation and
writes unoptimised baseline JPEGs at roughly double the necessary size.

- **Keep lossless masters** (PNG) and encode from them. Re-tuning quality later then
  costs seconds instead of a re-render.
- **Encode from the largest master you can get**, not from an already-reduced copy. On
  one Authors portrait, encoding from the 3152px original gave 320 KB against 376 KB
  from a 1280px intermediate — smaller *and* the better image.
- **`sips` cannot write WebP.** It exits 0 and produces no file. Use `cwebp`, and check
  the output exists — a silent encoder failure otherwise ships as missing assets.
- WebP beats JPEG on both size and fidelity for anything with smooth gradients (relief
  shading, sky, skin). For flat graphics the gap is smaller but still favours WebP.
- 1200px is chosen because nothing displays larger. Going higher costs storage on every
  device for pixels nobody sees.
- **Compare against the original before you ship the re-encode.** If all you have is a
  small, already heavily-compressed source that needs no downscale, q90 comes back
  *larger* — the encoder faithfully spends bitrate preserving the JPEG artifacts it was
  handed. One 231px portrait in the Authors deck went 18 KB → 126 KB that way. Encode,
  compare the two files, and keep the smaller, provided the app can decode the original
  format at all. A deck whose assets are a mix of `.webp` and `.jpg` is fine and
  expected — three of the 25 Authors portraits ship as their original JPEG.
  The second lossy generation you avoid is a bonus on top of the bytes.
- **If you fetch sources from Wikimedia Commons, don't trust the reported dimensions.**
  Commons never upscales, but it reports the width you *asked* for: request a 231px file
  at `iiurlwidth=2400` and you get the original back, described as 2400 wide. Feed that
  to a resizer and it upscales. Clamp to the reported original size first.

Decks published from this repo are served as GitHub Release assets proxied by
kennit.app, so Cloudflare Pages' 25 MB per-file limit does not apply to them — see
`PUBLISHING.md`. `publish_decks.py` still enforces a 25 MB cap by default, but as a
*product* decision rather than a hosting one: a deck's bytes are also what every device
stores and syncs through iCloud. Raise it deliberately (`--max-bytes`) if a deck
genuinely warrants it.

## Don't leak the answer into the prompt

The most common way to break a quiz deck is to put the answer on the question side. The
states deck did this twice:

- **Place names.** Labelling cities on a guess-the-state map names the state outright.
  Anything that identifies the subject belongs on the reveal only.
- **Elimination.** Naming all six neighbouring states lets you solve it without looking
  at the map at all. Legitimate as a difficulty choice — but make it a choice.

The same rule the app applies to hand-authored decks applies here: `relationship` and
`hint` must not contain `displayName`.

## Photo-answer decks

For `imageReveal` decks where the reveal is the same picture plus a marker — a map with
its capital starred — the two images are nearly identical, and shipping both stores the
same picture twice.

**Ship the second photo as a transparent overlay instead.** The app composites it over
the prompt rather than replacing it, so the shared pixels travel once. The states deck
rebuilt this way went from **13.6 MB to 8.3 MB** — 39% off the download, the on-device
storage and the iCloud sync together. Its 50 overlays are 22% of its asset bytes, for
the half of the deck that previously cost as much as the other half.

How much you save depends on how much ink the reveal adds: a lone capital star measured
13.5 KB against a 137 KB second image, while the states deck's overlays also carry three
city labels each and run 25–50 KB. Either way the overlay is a fraction of a second copy
of the map.

### The overlay is chosen by its alpha channel

This is part of the contract, not a hint. There is no manifest field for it — the app
reads the reveal image itself and decides:

| photo 2 | behaviour |
|---|---|
| **has an alpha channel** | composited **over** photo 1 |
| no alpha channel | **replaces** photo 1 (what every older deck does) |

So an overlay **must be encoded in a format carrying real alpha**, and must actually
declare it:

- **PNG** — colour type 4 or 6, or a `tRNS` chunk.
- **WebP** — `cwebp` from a transparent PNG. It emits the extended `VP8X` container with
  the ALPHA flag, or `VP8L` with its alpha bit set. **Plain lossy WebP (`VP8 `) cannot
  carry alpha at all**, so an overlay flattened to `VP8 ` silently becomes a replacement
  and your prompt vanishes behind an opaque near-copy.
- **JPEG has no alpha and can never be an overlay.**

Check before you ship — the FourCC at byte 12 tells you which WebP shape you have:

```sh
xxd -s 12 -l 4 deck-assets/reveal.webp    # want VP8X (or VP8L), never "VP8 "
```

`validate_deck.py` reports the mode each subject will use, so run it and read the output
rather than assuming.

Two more rules for overlays specifically:

- **Same pixel dimensions as the prompt.** The pair is drawn into one frame; a
  mismatched overlay is centred inside the prompt instead of registering with it, and
  your marker lands in the wrong place.
- **Don't reach for it when the two images genuinely differ.** The reveal replacing the
  prompt is still correct for a deck whose answer is a different picture. Overlays are
  for the case where the answer *is* the question plus a mark.

If you generate both from a tool that does label collision-avoidance, **render them in
one pass**. Two runs with different flags don't align: adding a capital label moves and
drops other labels, so the "same" base map isn't the same. Solve the layout once with
every layer present, then draw the overlay layers to a transparent canvas of the same
size.

## Publishing

- Set `writeLocked: true`. It stops a stray tap deleting a card out of a curated deck,
  and it's advisory — one tap turns it off, and a user rebuilding your deck to taste is
  a supported outcome.
- **Record provenance per image**, not per deck. The illustrated authors deck carries
  `sources.json` naming each original and its Wikimedia Commons page, and each build
  writes a `build-log-*.json` recording which portraits are AI-generated. Generate the
  deck description *from* that log so the two can't drift apart.
- **Disclose AI-generated imagery** and keep such decks import-only, so people who
  object can decline them.
- **Never publish photographs of private individuals.** Decks of real people are shared
  as files between the people in them, not from a public repo.
