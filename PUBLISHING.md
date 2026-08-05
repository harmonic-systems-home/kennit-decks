# Publishing a deck to kennit.app

The contract between **this repo** (which produces decks) and **kennit.app** (which
serves them). `DECK-FORMAT.md` is a different contract — that one is between a deck file
and the app, and applies to anyone building a deck. This one applies only to decks
published from here, and exists so the website needs no knowledge of any individual deck.

Where this document and `publish_decks.py` disagree, the script is right.

---

## How a deck reaches a user

```
build script  →  <slug>.kennitdeck  →  GitHub Release (tag: deck-<slug>)
                                             ↓
                    kennit.app/decks/<slug>.kennitdeck  (Pages Function proxy)
```

The website holds **no list of decks**. It reads `decks.json` from this repo and proxies
whatever it names, so publishing a new deck needs no change to the app repo.

## Why releases and not the repo

Built decks are gitignored here and stay that way. A 13.6 MB deck committed to git stores
a complete new blob on every rebuild — binaries don't delta-compress — and that history is
permanent and paid for by every clone. **Release assets are not in git history**: they can
be replaced and deleted, and they carry no size problem (2 GB per file).

`decks.json` *is* committed, because it's small text that benefits from history.

---

## The contract

### 1. Slug

A deck's **slug is its manifest `deck.id`**, unchanged. Not the filename — the file may be
called `US-State-Maps.kennitdeck` while the id is `us-states-maps`, and the id is the one
the app treats as identity.

Must match `^[a-z0-9][a-z0-9-]*$`. It appears in the public URL, so **it must never change
once published** — a changed slug is a dead link, and re-importing under a new id would
duplicate the deck in someone's app rather than update it.

### 2. Release

**One release per deck, at a fixed tag `deck-<slug>`, updated in place.** The tag does not
carry a version. That makes the download URL deterministic:

```
https://github.com/<owner>/kennit-decks/releases/download/deck-<slug>/<slug>.kennitdeck
```

so the website resolves a deck with **no GitHub API call, no token, and no rate limit** —
it is a plain fetch. That property is the reason for the fixed tag; don't switch to
versioned tags without replacing the proxy's URL construction.

Each release contains **exactly one asset**, named `<slug>.kennitdeck`.

> Publishing again replaces the asset, so there is no download history. That is
> deliberate: the app treats a re-imported deck as an *update* to the same subjects, so
> "the current version" is the only one that's meaningful to serve. Cut an extra
> immutable `deck-<slug>-vN` release if you want an archive; the website ignores it.

### 3. `decks.json`

Committed at the repo root. The website's only source of truth for what exists.

```jsonc
{
  "version": 1,
  "repo": "harmonic-systems-home/kennit-decks",
  "decks": [
    {
      "slug": "us-states-maps",        // = manifest deck.id, and the URL
      "title": "US State Maps",        // = manifest deck.name
      "description": "…",              // = manifest deck.description
      "subjects": 50,                  // people + pets, for the download page
      "imageReveal": true,
      "bytes": 13612044,               // of the published asset
      "sha256": "…",                   // of the published asset
      "updated": "2026-08-05",         // date this asset was published
      "disclosure": "Contains AI-generated portraits."   // optional, see below
    }
  ]
}
```

Every field except `disclosure` is **derived** — read from the built deck by
`publish_decks.py`, never hand-written, so it cannot drift from the file being served.

### 4. Disclosure

`DECK-FORMAT.md` requires AI-generated imagery to be disclosed and such decks to stay
import-only. Where that applies, set `disclosure`; the download page renders it beside the
deck. This is the one field a human writes.

### 5. Before publishing

`publish_decks.py` refuses to publish unless:

- `validate_deck.py` passes with no errors
- the slug matches the manifest `deck.id` and the slug pattern
- the deck is under the size cap (`--max-bytes`, default 25 MB) — not a technical limit
  through the proxy, but deck bytes are also per-device storage and CloudKit sync volume

---

## Publishing

```sh
python3 publish_decks.py states-deck/US-State-Maps.kennitdeck
python3 publish_decks.py --all              # every built deck found
python3 publish_decks.py --dry-run <deck>   # validate + show what would change
```

Then commit the regenerated `decks.json`. Requires `gh` authenticated with `repo` scope.

## What the website does

`kennit.app/decks/<slug>.kennitdeck` is a Cloudflare Pages Function in the **Kennit-App**
repo (`functions/decks/[[path]].js`) that proxies the release asset and re-serves it as
`application/octet-stream` with `Content-Disposition: attachment` — so Safari on iOS
offers "Open in Kennit" rather than trying to render the zip. It also serves
`/decks/index.json`, a same-origin copy of `decks.json`, which is what the download page
reads (same origin, so no CORS).

Responses are cached at Cloudflare's edge, so GitHub is contacted about once per deck
version regardless of traffic.
