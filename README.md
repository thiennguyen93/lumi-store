# lumi-store

The registry behind Lumi's in-app store. **Extensions today; other kinds —
snippet packs, pre-bound shortcut templates — are planned and the layout
leaves room for them**: everything extension-shaped lives under
`extensions.toml` + `ext/`, and publishes under `/extensions/` in the
output, so a future `templates.toml` + `tpl/` publishes beside it without
touching anything here.

The one promise this repo keeps: **the reviewed source is the shipped
artifact.** A submission is a PR holding source, pinned to a commit; CI
builds the wasm, packages it, signs it with the store key, and publishes
it. No developer-built binary is ever published, so nothing can be swapped
after review.

## Submitting an extension

1. Your extension is a public git repo: a Rust crate depending on
   `lumi-extension-api`, with `manifest.toml` beside the crate's
   `Cargo.toml`. The developer guide is
   [docs.lumikeys.app/extensions](https://docs.lumikeys.app/extensions) —
   a first extension, the manifest, the SDK reference, windows and
   publishing. Depend on the SDK from crates.io, as the guide does:
   `lumi-extension-api = "0.3"`. `ext/dev.thiennguyen.sample/sample/` is a
   working extension to copy from, and `ext/dev.thiennguyen.sample/api/` is
   the source of that crate, published from here; the in-tree extensions
   use it by path. The other two in-tree
   entries are fuller examples: `ext/dev.thiennguyen.keytest/` (a tab in
   Lumi's own Extensions pane) and `ext/dev.thiennguyen.rhythm/` (a
   game in a window of its own, network access and a hand-written
   front end).
   Writing it with a coding agent? `skills/lumi-extension/` is a skill for
   that, with a starter project: in Claude Code,
   `/plugin marketplace add thiennguyen93/lumi-store`, then
   `/plugin install lumi-extension@lumi-store`. Other agents can read its
   `SKILL.md` directly.
2. Open a PR that
   - adds your repo as a submodule under `ext/<your-extension-id>`,
     pinned to the exact commit you are submitting, and
   - adds one entry to `extensions.toml`:

   ```toml
   [[extension]]
   id = "dev.you.thing"      # must equal the id in your manifest.toml
   path = "ext/dev.you.thing" # the submodule
   subdir = "."               # where the crate + manifest live inside it
   web = "web"                # optional — see "A built front end" below
   category = "Productivity"  # the shelf in Lumi's Extension Store
   ```

   `category` is one of Productivity, Writing, Windows, Design,
   Developer or Utilities. It is the store's word for the extension,
   settled in review, and so is `featured = true`, which puts it among
   the plates turning over at the top of Discover — neither is a manifest
   key, because neither is the author's to claim.

   `beta = true` draws a **Beta** tag beside the extension's name in
   Lumi's Extension Store and on lumikeys.app: still being finished, and
   may change. Ask for it in your PR. It is a word about the extension,
   not about a version, so it is lifted by deleting the line, with no new
   release — and your versions stay plain `1.2.0`. Do not write
   `1.2.0-beta.1` instead: Lumi compares versions as three numbers, and a
   copy installed at a pre-release version is never offered an update. A
   Lumi from before the tag ignores it and draws none.

   Pictures for your extension's page in the store go in your manifest,
   from your own source (not a built front end):

   ```toml
   [extension]
   screenshots = ["shots/panel.png", "shots/settings.png"]
   ```

   At most 4, each a PNG or JPEG of at most 1 MB, made at 16:10 (1280×800)
   so Lumi's frames show them whole. Lumi's installer ignores the key; the
   store publishes the files beside your package. How the first-party
   extensions' pictures are made is under "Store pictures" below.

   A demo video goes beside them, as a link to it on YouTube:

   ```toml
   [extension]
   video = "https://youtu.be/3xeg8odiBO8"
   ```

   One video, landscape — a link from Share or the address bar, not a
   Short, a playlist or a channel. It leads the pictures on your page:
   Lumi draws it as a tile that opens the video in the browser, and
   lumikeys.app plays it in place. The store takes YouTube's own picture
   of the video and publishes it beside your package, so a page opened in
   Lumi asks nothing of YouTube until somebody presses play; a link to a
   video that is not there fails the PR. Like `screenshots`, the key is
   in your manifest, so adding or changing it is a new version.

   The longer words for that page go in a `STORE.md` beside your
   manifest. Without one, the page shows your manifest's one-line
   `description`. Lumi draws a small part of markdown: `#` headings,
   paragraphs, `-` and `1.` lists, **bold**, *italic*, `code`, fenced
   code, `---`, and links that start with `https://` (they open in the
   browser). Anything else, HTML included, is shown as the characters it
   is. UTF-8, at most 16 KB. The store publishes it named by its content,
   so an edit is picked up without bumping the version.

   Every release needs notes: a `CHANGELOG.md` beside your manifest, one
   `## <version>` section per release, newest on top.

   ```md
   # Changelog

   ## [Unreleased]

   ## [1.2.0] - 2026-09-30
   ### Added
   - Pin the panel so it stays open while you paste.
   ### Fixed
   - Search keeps text cased as it was copied.
   ```

   The file is required, and its newest section must be the version your
   manifest ships — a bump without notes, or notes without a bump, fails
   the PR. The headings Keep a Changelog, release-please, git-cliff and
   changesets write are all accepted (`## 1.2.0`, `## v1.2.0`,
   `## [1.2.0] - 2026-09-30`, `## [1.2.0](…) (2026-09-30)`); the date is
   optional. Versions go newest first, each once; a section holds the same
   small markdown as `STORE.md`, at most 4 KB. Anything above the first
   `##` and an Unreleased section are not published. Write for the person
   using your extension rather than for its code.

   To start a section, bump the manifest's version and run

   ```bash
   python3 scripts/changelog.py draft dev.you.thing
   ```

   It puts your commits since CHANGELOG.md last changed on top, grouped
   from Conventional Commit subjects (`feat` → Added, `fix` → Fixed,
   `perf` → Improved; chore, refactor, style, docs, test, ci and build
   left out) — a draft to reword, not the finished notes.

   The file also rides inside your package, so Lumi's **Changelog** tab
   on your extension's page reads it from the installed copy — what that
   Mac has, offline included. `[tabs.changelog]` in your manifest renames
   that tab, hides it or draws it with a page of your own; the same table
   does the same for About, Settings and Shortcuts.

   The store publishes your newest 20 sections for Lumi's store page (as
   many as fit in 32 KB), and every section for lumikeys.app's What's new,
   each file named by its content.
   After a release merges, the store proposes a short summary of it in
   English and Vietnamese — a headline and up to six plain sentences, for
   Lumi's update list and lumikeys.app — as a PR adding
   `release-notes/<id>.json`. Review or edit it there. A summary is pinned
   to the notes it was written from: edit a section and its old summary
   stops showing until a new one is merged, and the notes are shown
   instead.

3. Review is human, of source: the manifest's capabilities against what
   the code actually calls, nothing phoning home, no misbehaviour shipped
   as a feature. Updates are PRs that bump the submodule commit and the
   manifest version, with a `CHANGELOG.md` section for that version. The
   crate's `version` in `Cargo.toml` (and its row in a committed
   `Cargo.lock` — `cargo update -p <crate> --offline` moves it), and
   `version` in `web/package.json` for an entry with `web`, move with it:
   the PR is refused while any of them names another number.
4. Every PR is checked first: CI validates each manifest, builds each
   extension from source and packs it, and signs nothing — the job holds
   no secret, because a submission's build script runs inside it. Run the
   same thing locally with `python3 scripts/publish.py --check`.
5. Merging is publishing: CI rebuilds every listed extension from source,
   signs the packages, and rewrites the index — in two halves that never
   share a job. Each extension builds on a runner of its own, holding no
   secret and a read-only token, and hands on what it compiled —
   `extension.wasm`, and `ui/` for an entry with a built front end — and
   nothing else. The signing job runs no build and no submission's code:
   it packs the manifest and icon (and a hand-written `ui/`) from the
   reviewed source, signs, and publishes. `.github/workflows/publish.yml`
   says why at length.

### A built front end

Windows can be plain HTML and JS in `ui/`, packed as written — or a
React/TypeScript (or any bundler) project the store builds, the way it
builds the Rust. Set `web` on the entry to a directory beside the
manifest holding:

- `package.json` with `"packageManager": "pnpm@<version>"` and a `build`
  script that writes `dist/` (Vite's default);
- `pnpm-lock.yaml`, committed — the build installs from it only.

CI runs `pnpm install --frozen-lockfile --ignore-scripts` then
`pnpm run build` in the no-secret build job, and ships `dist/` as the
package's `ui/`. Review reads the TypeScript and the lockfile; the bundle
is never committed — an entry with `web` set and a `ui/` directory in the
source is refused, because a committed bundle is a binary swapped past
review. The page's CSP (`default-src 'self'`) still applies: production
builds only, no inline `<script>`.

### First-party private entries

The store owner's own extensions may be closed source. Such an entry is a
private repo pinned as a submodule like any other, with two differences:

- `update = none` on its submodule in `.gitmodules`, so a recursive
  checkout — a contributor's, or CI's — skips it rather than failing on a
  repo it cannot read;
- `private = true` on its entry in `extensions.toml`.

CI checks it out with a read-only deploy key of its own
(`scripts/fetch-private.sh`): a deploy key opens one repository, so each
private entry has a secret named after the last part of its id —
`SCREENSHOT_DEPLOY_KEY` for `dev.thiennguyen.screenshot`, `STICKY_DEPLOY_KEY`
for `dev.thiennguyen.sticky` — passed in each workflow step that fetches.
The entry's own build leg is handed only its own key; the signing job gets
them all. Each key is deleted before any build script runs. The package
is still built from the pinned source and signed by CI — no developer-built
binary — and is published like every other, so its wasm and ui/ are
public; only the source is not. A fork's pull request has no key, and
`publish.py --check` skips the entry and says so.

What it publishes is held to that. The manifest is packed without its
comments — they are the author's notes on the source — and must read
exactly as the source's does, or the pack fails. Its Rust builds with
`--message-format=short`, so a warning in the public Actions log names a
line rather than quoting it.

To check it out locally, with access to the repo:

```bash
git submodule update --init --checkout ext/dev.thiennguyen.screenshot
```

This is not open to third-party submissions: the store's promise to
everyone else is still a public repo, reviewed before it ships.

### Following a first-party entry

A private entry may also say `follow = true`. Then a new version is one
push away: bump the version and the CHANGELOG in the extension's own repo,
push to its `main`, and within a quarter of an hour `.github/workflows/follow.yml`
opens the pull request that moves its pin — titled with the version, with
the CHANGELOG sections it moves past and a link to the check that built and
packed it. Merging it publishes it, as merging any pin does. A later
version, pushed before that one is merged, brings the same pull request up
to date (`follow/<id>`). Commits on `main` that leave the version as it is
propose nothing.

Only a private entry may be followed (`publish.py` refuses `follow` on any
other): following moves a pin with nobody reviewing the commit, which is
the owner's to do for the owner's own source and nobody else's. The look
uses the entry's read-only deploy key; the check is check.yml's, with no
token that writes; the job that pushes the branch and opens the pull
request builds nothing and holds no key (`scripts/follow.py`).

It needs the repository setting "Allow GitHub Actions to create and approve
pull requests" (Settings → Actions → General); without it, the propose job
fails and says so. Run it by hand from the Actions tab (`follow`, Run
workflow) to look at once.

## Store pictures

The first-party extensions' `screenshots` are promo pages: a headline over
the extension's colour, the page in a Lumi window, a callout. They are
taken the same way every time, without a Lumi build:

- `scripts/preview/promo/<id>.json` — each shot's headline, callout, page,
  window size and `theme`. Beside those, a shot may say how it is framed:
  `frame` is `"panel"` (no title bar) or `"unified"` (no title bar, the
  traffic lights drawn where Lumi puts them over a page that is its own
  title bar, centred in `band`, 52 by default); `top` and `left` move the
  window from where it would stand; `zoom` draws a small page larger, its
  `width` and `height` still the page's own; `transparent` drops the
  window's background and shadow, for a see-through panel;
  `menubar` (`{ "item": "<file under ui/>" }`, and `clock` for its time)
  draws a stretch of the menu bar over the window, the item pressed over
  its middle and the panel's arrow under it, for a panel at
  `position = "menu-bar-item"` — leave room above the window with `top`;
  and `"beta": true` beside `color`, for an entry that is `beta = true`,
  draws the Beta tag beside the name on every callout;
- `scripts/preview/shots/<id>-<n>.js` — an optional scene run in the page
  before the picture (a row clicked, a field filled);
- `scripts/preview/<id>.json` — what the stand-in bridge answers `call`
  with. An extension with a built front end has its own stand-in instead,
  in its web/ source, which is the data the pictures show.

1. For an extension with a built front end, start its dev server:

   ```bash
   pnpm -C ext/<id>/web dev --port 5173 --strictPort
   ```

2. Serve the extension's pages with the stand-in for Lumi's bridge.
   `--proxy` is only for a built front end, so the promo page and the
   extension's page share an origin and a scene can reach into it:

   ```bash
   python3 scripts/preview_ui.py ext/<id> --port 5191 --proxy http://127.0.0.1:5173
   ```

   It reads Lumi's stylesheet from `../lumi/src-tauri/src/ext/lumi.css`;
   point `--lumi-css` elsewhere if Lumi is not checked out beside this
   repo. Restart it after editing a promo JSON — it is read once. It
   answers `/__lumi__/app-icon/<bundle id>` with the icon this Mac draws
   for that app, as Lumi does, so a page that shows where something came
   from shows real icons rather than a stand-in.

   A private entry keeps its promo spec and scenes in its own repo, beside
   its pictures, so nothing of it lands in this public one: pass the spec
   with `--promo` (the screenshot extension's is
   `ext/dev.thiennguyen.screenshot/shots/promo.json`, its scenes
   `shots/scenes/<n>.js`).

3. Take each shot at 1280×800, scale 1, into the path the manifest's
   `screenshots` lists (needs Google Chrome in `/Applications`):

   ```bash
   node scripts/screenshot.mjs "http://127.0.0.1:5191/__promo__/?shot=1" \
     ext/dev.thiennguyen.keytest/shots/1-clean.png \
     scripts/preview/shots/dev.thiennguyen.keytest-1.js 1280 800 1
   ```

   Pass `""` for the scene when a shot has none. A shot's `theme` is
   applied on its own: a page drawn in Lumi's colours follows the system's
   scheme, so a `"dark"` shot is loaded with `prefers-color-scheme: dark`.
   `THEME=light|dark` overrides it.

Look at every picture before committing it: each must stay under 1 MB.

## Store media

The cover and preview clip Lumi's Discover draws for a featured extension
are the store's, like `featured`: they live here, in
`store-media/<id>/<slot>/`, not in the extension's repository, and changing
them never needs a new version of the package.

A *slot* is one place in one of Lumi's UI kits at one size, listed in
`store-media/slots.json` with its cover size and its clip's size, length and
weight. A new kit or a redesigned store **adds** a slot and never changes
one: a Lumi asks only for the slots it draws, so the media made for a shipped
Lumi stays right for it, and an extension can carry media for several slots
at once. An extension with nothing for a slot is drawn from its icon's
colours.

A slot's folder holds:

| File | |
|---|---|
| `cover.png` or `cover.jpg` | required; exactly the slot's cover size |
| `preview.mp4` | optional; the clip played in the cover's place when somebody presses play — the slot's size, length and weight at most |
| `preview.focus.json` | optional, with a clip: `{fps, step, points: [[x, y], …]}`, where the action is every `step` frames (0..1 of the clip), for the glass pane beside it to follow |

`publish.py` checks every file against its slot — a PNG or JPEG by its bytes
and size, an MP4 by its own boxes (size and length, no ffmpeg needed), the
focus track's shape — refuses any folder or file it does not know, and
publishes them named by their content under the entry's `media` in the index.
A folder for an id the store does not list fails the PR. The first-party
covers and clips are made in `lumi-promo/src/store-previews/` (Remotion), one
render per slot.

## What CI enforces

`scripts/publish.py` re-runs the checks Lumi's own installer runs —
id/name alphabets, the supported-capability set, param kinds, selects with
options — so a submission fails in the PR, not on somebody's Mac. (The
long-term shape is Lumi shipping its installer's checks as a standalone
check tool; until then this mirror is kept deliberately strict.)

`CHANGELOG.md` is held to the rules under Submitting, and
`release-notes/<id>.json` to its shape: for each version the changelog
still has, the sha256 of that version's notes and a `lumi_notes` summary
with an `en` and a `vi` headline (≤ 70 characters) and 1–6 items
(≤ 110), plain text. `python3 -m unittest discover -s scripts -p
'test_*.py'` runs the parser's own tests.

The manifest's `version` is the only one Lumi reads, so it is the one the
others are held to: the crate's in `Cargo.toml` — a `version.workspace =
true` read from the workspace above it, within the submodule — the
crate's own row in a committed `Cargo.lock`, and `web/package.json`'s for
an entry the store builds a front end for. Each that names another number
is listed in one refusal. A version left out is refused too, with the line
to write; a `Cargo.lock` that is not committed is not asked for.

Packages are reproducible tarballs (fixed metadata, sorted entries), but
the wasm in them is whatever the runner's Rust builds, and two runner
images build one source into two components. So a version is published
once: while the store serves it, every later run publishes the package and
signature it first went out as, and a source that changes under it stops
the run — on the pull request — until it has a version of its own. The
store page's own files (`STORE.md`, the screenshots' folders) change
without one.

## Owner setup (once)

1. **Keypair** — passwordless on purpose: the GitHub secret store is the
   wall, and CI has no tty to type a password into.

   ```bash
   brew install minisign        # or apt install minisign
   minisign -G -W -p store.pub -s store.key
   ```

   - Contents of `store.key` → repo secret **`STORE_SIGNING_KEY`**. Never
     commit it; treat a leak like a leaked updater key (anyone could sign
     packages every copy of Lumi trusts).
   - The base64 line of `store.pub` → compiled into Lumi as the store
     key (with its verification tests fed real vectors).
2. **Pages** — done: deploys from the `gh-pages` branch the CI run
   creates, and the account's Pages custom domain serves it at
   `https://thiennguyen.dev/lumi-store/extensions/index.json`, which is
   the URL compiled into Lumi's store client and the `BASE_URL` the
   index's own links carry. Moving hosts later is one flip of each.
3. **Discussions** — done: enabled, with an **Extensions** category in
   the Announcement format (only maintainers open threads; anyone can
   reply and react). Every publish runs `scripts/discussions.py`, which
   opens one thread per listed extension, keeps its title and body in
   step with the manifest, and hands `{number, url}` to the index as the
   entry's `discussion`. Lumi reads the ❤️ count on that thread live —
   one unauthenticated `GET /repos/thiennguyen93/lumi-store/discussions`
   covers every extension — so nothing about hearts is ever published
   here. Renaming or deleting the category breaks the job, not the
   release: the index then carries `discussion: null`.
4. **Cloudflare purge** — `thiennguyen.dev` is Cloudflare in front of
   Pages, which kept the old `index.json` for about ten minutes after a
   publish. The `purge` job drops it once Pages serves the new one. It
   needs:
   - Repo secret **`CLOUDFLARE_PURGE_TOKEN`**: an API token with only
     **Zone → Cache Purge → Purge**, for the `thiennguyen.dev` zone alone.
   - Repo variable **`CLOUDFLARE_ZONE_ID`**: that zone's id, from the
     zone's Overview page.

   Without them the job warns and the store still publishes. A site that
   fetches the index from a browser gets a line in the job's `ORIGINS`,
   because Cloudflare caches one copy per `Origin` header. Excluding
   `Origin` from the cache key in a Cache Rule for `/lumi-store/*` would
   make that list unnecessary; Pages answers every origin with
   `access-control-allow-origin: *`, so nothing relies on the copies
   being separate.

## License

Everything in this repo is under the MIT License ([`LICENSE`](LICENSE))
unless a folder says otherwise:

- `ext/dev.thiennguyen.vietnamese/` is GPL-2.0-or-later, because its
  Vietnamese word list is GPL — its own `LICENSE` and
  `THIRD-PARTY-NOTICES.md` carry the detail.
- A submodule under `ext/` is a repo of its own, under the licence that
  repo carries; this one holds only the commit it is pinned to. The
  first-party private entries are closed source.
- The MIT License covers code and text, not the name Lumi or Lumi's logo.
