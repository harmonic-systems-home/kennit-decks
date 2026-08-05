# Authors (Illustrated)

The Authors deck with painted portraits, for the flavour of the old *Game of Authors*
card decks. Same roster, same `about` text, same relationship links — only the pictures
differ.

**This deck is import-only, on purpose and permanently.** The portraits are AI-painted,
which some people reasonably object to, so it ships as an opt-in download from the
website rather than seeding itself into the app on launch the way Presidents and Authors
do. `tools/gen_xcodeproj.py` keeps `authors-illustrated-deck` in `IMPORT_ONLY_DECK_DIRS`
so a built deck here can't be swept up by the bundling glob by accident.

## Licensing

Every portrait is painted from a **public-domain** photograph already used by
`authors-deck`, whose licensing was verified when that deck was built. The record lives
in `authors-deck/build-log.json` (Commons page + licence for all 25) and is copied into
`sources.json` here, so each painted portrait can be traced to the original it came from.

## Workflow

```
1. python3 authors-illustrated-deck/extract_originals.py
      → originals/<Commons stem>.jpg   (25 verified PD portraits)
      → sources.json                   (person ↔ original ↔ provenance)

2. Paint each original, one at a time, using the prompt below.
      → painted/<same stem>-painted-chatgpt.png

3. python3 authors-illustrated-deck/build_illustrated_deck.py --all-rosters
      → Authors-Illustrated.kennitdeck      (all 25)
      → Authors-Illustrated-13.kennitdeck   (a 13-author subset)
```

Step 3 works on partial progress: it builds from whatever is painted so far and lists
who's outstanding, so it doubles as the progress tracker through the 25.

## Rosters

`rosters.json` defines which authors go in which build. `--roster <name>` builds one,
`--all-rosters` builds every one; the default is `full`.

- **full** — all 25.
- **classic13** — thirteen, matching the *size* of the 1861 Game of Authors deck but not
  its roster, chosen for names still widely recognised today. Reverting to the historical
  thirteen would undo the gender balance and would also keep some of the least-read names
  in the set: Scott and Cooper have faded further than most of the writers added for
  balance, while that balance is what brought in Austen, Mary Shelley and Dickinson.

Each roster gets its **own deck id, and person ids namespaced from it**. That isn't
cosmetic: `StableID.uuid(for:)` hashes a manifest person id under a fixed namespace with
no deck component, and `LinkService.fetchPerson(id:)` resolves a UUID by scanning every
`Person` in the store. Two decks sharing a person id can therefore cross-wire each
other's relationship links — and someone offered both of these will quite reasonably
install both. Roster ids are validated against `sources.json`, so a typo fails the build
rather than silently dropping an author.

**Naming.** A painted file is matched to its author by prefix, against *either* the
author's name or the original's filename stem — `Emily_Bronte-painted-by-chatgpt.png` and
`Emily_Brontë_by_Patrick_Branwell_Brontë_restored-painted.png` both find Emily Brontë.
Case, separators and accents are ignored, and the trailing `-painted-chatgpt`,
`-painted-by-chatgpt` etc. don't matter.

**`painted` in the filename is a label, not a filter.** Everything in `painted/` goes
into the deck; the word decides only whether that portrait is recorded as AI-generated.
So a file named for the model run (`Emily_Bronte-painted-by-chatgpt.png`) is logged as
AI-painted, and an original dropped in under its Commons name is logged as original
artwork. Getting this wrong misstates what the deck claims about itself, which is the
whole reason it isn't bundled — so keep `painted` in the name of anything the model made.

The build warns if a portrait matches no author (a typo, usually — this is how
`Nathaniel_Hawthorn` was caught missing its final `e`) or if one file is claimed by two
authors. Portraits may sit in `painted/` or loose in this folder; both are searched.

## Some authors are used as-is

Six were already painted from life in their own century, so running an oil painting
through a model to get an oil painting gains nothing. Their originals go straight into
`painted/` under their Commons filenames:

Shakespeare (Chandos portrait, John Taylor) · Walter Scott (Thomas Lawrence) · Charlotte
Brontë (her brother Branwell) · Mary Shelley (Rothwell) · George Eliot (D'Albert Durade)
· Frances Burney (Edward Francisco Burney)

Every build writes `build-log-<roster>.json` — per author: which portrait was used,
whether it's AI-painted, and the original's licence and Commons page. That file is what
backs both the licensing claim and the AI-content disclosure, so it's regenerated on
every build rather than maintained by hand.

Built `.kennitdeck` files are gitignored (regenerate them). `originals/` is regenerable
from `authors-deck` at any time. The painted PNGs are **not** regenerable — they're the
hand-produced artefact, and they are tracked.

## Replacing a bad painting source (`overrides.json`)

A portrait can be perfectly good as a record and still be a poor thing to paint *from*.
Cassandra Austen's c.1810 sketch of Jane is the case in point: it's the only likeness
drawn from life, but it's unfinished and gives the model almost nothing to work with.

`overrides.json` swaps in a better public-domain image for those, keyed by person id.
`extract_originals.py` honours it — it skips extracting the authors-deck portrait for
that person (so the replaced one doesn't linger in `originals/` and catch a painted file
by stem-match) and writes the replacement's provenance into `sources.json` instead. This
matters because `sources.json` is regenerated on every run, so a hand-placed file would
otherwise silently revert to the wrong provenance.

Replacements are **not** fetched automatically — they usually need cropping, which is a
judgement call. Put the finished file in `originals/` under the `file` name; if it's
missing the extract script says so and prints the Commons page to get it from.

Currently overridden:

| author | replacement | why |
|---|---|---|
| Jane Austen | 1870 Lizars engraving from *A Memoir of Jane Austen*, cropped to the oval | Cassandra's sketch is unfinished and too rough to paint from |

The Austen replacement is an idealised Victorian likeness (engraved by William Home
Lizars after James Andrews' watercolour, itself after that same sketch) rather than one
drawn from life — but it is overwhelmingly the most recognisable image of Austen, which
is what a name-learning deck actually wants. Public domain: published 1870, every
contributor long dead. Cropping was required because the plate carries an engraved
caption and publisher line, and the prompt forbids text and frames.

## The prompt

`prompt.txt`, used unchanged for every portrait so the set reads as one deck rather than
25 separate experiments.

**It deliberately specifies no pixel size.** Measured against the first three, the model
preserves the *input* aspect ratio and normalises to roughly 1.5 MP on its own:

| author    | original    | painted     | ratio in → out |
|-----------|-------------|-------------|----------------|
| Twain     | 756×1061    | 1057×1488   | 1.40 → 1.41    |
| Cooper    | 600×764     | 1112×1414   | 1.27 → 1.27    |
| Rossetti  | 250×294     | 1163×1352   | 1.18 → 1.16    |

So a size or bounding-box instruction has nothing to fix, and asking for one risks the
model *cropping or padding* to comply — which fights "preserve the overall composition,"
the line the likeness depends on. `build_illustrated_deck.py` handles final sizing
anyway (`sips -Z`, default 1200 max dimension).

Aspect consistency across the deck, if it's wanted, belongs upstream: the originals
range from 1.18 (Rossetti) to 1.76 (Charlotte Brontë), and cropping them to a fixed
portrait ratio before painting is deterministic, where a prompt instruction would need
re-checking 25 times.

## Low-resolution originals — settled, don't re-litigate

Four originals are small enough that the model is upscaling heavily rather than painting
from detail:

| author              | original | upscale to reach ~1.5 MP |
|---------------------|----------|--------------------------|
| Anne Brontë         | 231×290  | ~5×                      |
| Christina Rossetti  | 250×294  | ~4.7×                    |
| Elizabeth Gaskell   | 318×400  | ~3.7×                    |
| Thackeray           | 465×582  | ~2.5×                    |

**Decision: keep them.** The painted Rossetti — the worst case at 4.7× — was judged good
enough by eye, so the others should be fine too. Chasing better scans was investigated
and isn't worth it:

- **Commons has no larger version** of the Rossetti drawing. 250×294 is the native file,
  not a thumbnail.
- **The British Museum has a high-resolution scan** of the same drawing (object
  P_1937-0508-31), but the BM offers collection images under **CC BY-NC-SA 4.0**, not
  public domain. The NC and SA terms are both awkward for an App Store product, and
  every other image in this deck is cleanly PD via Commons. One mixed-licence portrait
  isn't worth the resolution. (The *drawing* is public domain — Dante Gabriel Rossetti,
  d. 1882 — but the museum's *photograph of it* is what you'd be downloading, under
  their terms.)
- **Alternative Christina portraits were checked and rejected**: the Pistrucci portrait
  (1050×1260) dates from 1839, when she was eight; the Lewis Carroll 1863 photographs
  are correctly identified but show her in profile with her head down, and cropping to
  her face yields barely more than the 250×294 already in hand.

If this comes up again, the general lesson: **verify plates by looking at the pixels, not
the file title.** A candidate from *The Rossettis: Dante Gabriel and Christina* (1900)
described on Commons as a Rossetti portrait turned out to be one of Dante Gabriel's
Pre-Raphaelite subject pictures. That book covers both siblings, so most of its plates
are his artworks rather than portraits of her.
