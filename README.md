# Kennit decks

Premade decks for [Kennit](https://kennit.app) — the ones you download and import,
rather than the two that ship inside the app.

Each folder builds one `.kennitdeck`: a zip of a `manifest.json` plus its images. The
app imports it; nothing here is compiled into the app.

**Building one? Start with [DECK-FORMAT.md](DECK-FORMAT.md)** — the contract the app
enforces, plus what to do about compression, prompt hygiene and publishing. Check your
result with `python3 validate_deck.py your-deck.kennitdeck`.

| deck | what it is |
|---|---|
| [`states-deck/`](states-deck/) | US and Mexican states — guess the state from its relief map, reveal shows the capital and largest cities. One builder, one deck per `--region` |
| [`moon-features-deck/`](moon-features-deck/) | The 90 features of the Astronomical League's Lunar program, ringed on NASA-rendered Moon views (image-reveal) |
| [`authors-illustrated-deck/`](authors-illustrated-deck/) | The Authors roster with painted portraits, in the style of the old author card games |

## Why these live outside the app repo

Kennit bundles two decks (Presidents and Authors) and seeds them on first launch.
Their build inputs stay in the app repo, because a release build shouldn't depend on a
second checkout being present at the right commit.

Everything here is **import-only** — downloaded from the website, never bundled. That
makes it a different lifecycle: these can be rebuilt, retuned and republished without
touching the app, and the app can ship without them existing at all.

## Building

Built `.kennitdeck` files are **not tracked** — they're large binaries that change
whenever a source image or an encoder setting does. Build them locally, or take them
from a release.

Each deck's README has its own instructions. Two of them reach outside this repo, and
both expect sibling checkouts under the same parent directory:

```
Development/GitHub/
  kennit-decks/            <- this repo
  Kennit-App/              <- authors-illustrated-deck reads authors-deck from here
  map-generation-toolset/  <- states-deck renders through this
```

## House rules

**Nothing here may contain photographs of private individuals.** This repo is public.
Community decks — the ones with real neighbours in them — are built in the app and
shared as files between the people in them. They never come here, and there is no
version of "just for testing" that makes it fine.

**Every image must be traceable to a licence that permits it.** The decks record this
per image rather than by assertion: `authors-illustrated-deck/sources.json` names the
original and its Wikimedia Commons page for every portrait, and each build writes a
`build-log-*.json` saying which portraits are AI-painted and which are original artwork.
If you add a deck, add the equivalent.

**AI-generated imagery is disclosed, not hidden.** The illustrated authors deck is
import-only specifically because some people object to AI imagery and should get to
decline it. Any deck that uses it says so in its description, and the description is
generated from the build log so it can't drift out of date.
