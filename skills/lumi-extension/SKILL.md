---
name: lumi-extension
description: Write, build, package, install and debug extensions for Lumi, the macOS app for keyboard shortcuts, snippets and automations. Use when the user wants a Lumi extension, mentions lumi-extension-api, a Lumi manifest.toml, Lumi commands, flow nodes, windows or panels, or wants to install, test or publish a .tar.gz extension package for Lumi.
---

# Writing Lumi extensions

A Lumi extension is a Rust crate compiled to a WebAssembly component
(`wasm32-wasip2`), shipped beside a `manifest.toml` in a `.tar.gz`. It runs in
Lumi's sandbox and reaches **exactly what its manifest declares**: Lumi checks
every call at runtime.

This skill is the workflow and the traps. The docs are the single source of
truth; read them before using any API you have not used before:

| Need | Read |
|---|---|
| First extension, how a run works, run limits | https://docs.lumikeys.app/extensions |
| Every manifest table and key, capabilities, the package | https://docs.lumikeys.app/extensions/manifest |
| Every SDK function, what it needs, what it costs | https://docs.lumikeys.app/extensions/sdk |
| Windows, panels, overlays, the page bridge (`/__lumi__/…`) | https://docs.lumikeys.app/extensions/windows |
| Assistants (`[[agent]]`, `lumi::agent`) | https://docs.lumikeys.app/extensions/agent |
| Store submission, changelog, updates | https://docs.lumikeys.app/extensions/publishing |

Each page has a markdown version: add `.md` to the URL (for example
`https://docs.lumikeys.app/extensions/sdk.md`, and `/extensions.md` for the
first page). `https://docs.lumikeys.app/llms.txt` indexes all pages, and
`https://docs.lumikeys.app/llms-full.txt` holds the whole site in one file
(about 1.2 MB). Fetch the one page you need, or grep `llms-full.txt` for a
function or key name. Do not guess signatures.

## Workflow

1. **Scaffold.** Copy `template/` from this skill into a new directory. It is
   one command, `greet`, with a `name` param and no capability, answering
   "Hello, world!". Then:
   - set `id` in `manifest.toml` (reverse-DNS, lowercase, e.g. `dev.you.thing`).
     The id can never change once people install it.
   - rename the crate in `Cargo.toml` if you like. `scripts/package.sh` reads
     both names.
   - keep `version` the same in `manifest.toml` and `Cargo.toml`.
   - check the target is installed: `rustup target add wasm32-wasip2`.
   - for storage, timers, a window or fetching, start from
     [references/recipes.md](references/recipes.md): each recipe there was
     built and run against Lumi.
2. **Write the code.** Implement `lumi::Guest` and call `lumi::register!` once
   at the crate root. The five methods are `run_command`, `run_node`,
   `run_ui`, `on_lifecycle` and `on_event`. Answer unknown names with
   `Err(...)`, not a panic.
3. **Declare it in the manifest.** Every `[[command]]`, `[[node]]`,
   `[[settings]]`, `[[window]]` and `[[page]]` the code handles, every
   capability the code calls, every event it listens for (`events = [...]`), and
   `min-lumi-version` for the newest feature you use.
4. **Build:** `cargo build --release --target wasm32-wasip2`.
5. **Package:** `bash scripts/package.sh` builds and writes `<id>.tar.gz` (with
   `manifest.toml`, `extension.wasm`, and `icon.svg`, `CHANGELOG.md` and `ui/`
   when they exist). It prints the absolute path.
6. **Install.** See "Testing on the Mac" below. The review sheet says
   **not signed** for a package you built. That is expected: only the store
   signs packages.
7. **Run** the command, then **read what went wrong**, **fix**, rebuild,
   re-package, install again, and run again.

## Params

A command's params reach `run_command` as one JSON object whose values are
all strings, whatever the field's `kind` — parse a `number` or `bool`
yourself. A field left alone arrives at its manifest `default` (from a
shortcut and from `lumi_extension_run` alike); one with no default that
nobody filled is absent. `required` is asked only of the shortcut sheet, so
check the value in code. The template's `param` helper reads one.

Kinds: `text`, `textarea`, `number`, `bool`, `select`, `segmented`,
`slider`, `multiselect`, `template`, `app`, `keys` — `lumi_extensions_list`
shows each param's kind as a manifest spells it.

**What the person sees.** An `Ok` answer goes back to the caller —
`lumi_extension_run`, a flow — and is never shown to someone pressing a
shortcut: call `lumi::alert(&answer)?` when they should see it. An `Err`
sentence *is* shown to them, worded "<Name> refused: …", so a failure they
can act on is `Err("Check your internet connection and try again.")`.

## Testing on the Mac

**With the Lumi MCP server** (when the `lumi_*` tools are connected):

1. `lumi_extension_install` with `file` set to the absolute path of the
   `.tar.gz`. Lumi shows the person the same review sheet as a dropped file
   and installs only when they press Install, so tell them to look at Lumi.
   A higher `version` of an installed id is offered as an update: raise the
   patch version for every build you install. Installing waits on the
   person — poll `lumi_extensions_list` every few seconds until the id and
   version are there; if told a review is already showing, wait and ask
   again. The listed `version` tells you which build answers;
   `lumi_extension_run` does not.
2. `lumi_extensions_list`: confirm it is installed and on, and see its
   commands and their params.
3. `lumi_extension_set_on` with `on: true` if it is off.
4. `lumi_extension_run` with `id`, `command` and `params` (a JSON object
   with the command's params). It answers with what `run_command` returned, or
   its error.
5. `lumi_extension_problems` with `id`: the last 20 failed runs of an
   extension installed from a file, newest first. Each has `during` (what
   ran: `command greet`, `event timer`, `node tidy`, `ui main config`,
   `lifecycle installed`), `said` (the error as Lumi reported it) and, for a
   crash or a timeout, `detail`: a panic's own sentence with its file and
   line (`panicked at src/lib.rs:8:5: …`), the trap, and your functions it
   was in, innermost first. Read it after anything that did not do what you
   expected, above all things that did not run from `lumi_extension_run`
   (events, timers, windows). Installing a new build clears the list.

If a tool is missing or refuses (some Lumi versions take only a store `id`,
not a `file`), fall back to the manual way.

**Without MCP:** tell the person to open Lumi **Settings → Extensions** and
drag the `.tar.gz` onto the list, or press **Install from file…** on the
Extension Store's **Installed** tab. Then bind the command to a shortcut
and press it. A run that fails is reported to them by Lumi. Ask them to
paste the exact text.

A command answer is not shown to the person. Use `lumi::alert(...)` to
show something. When you test through `lumi_extension_run`, the returned
string is what you read. MCP cannot see a window: "no problems" does not
prove a page works, since a `call` that never happens leaves nothing
behind — ask the person to look.

## Manifest checklist

Check this before every build. Lumi names the key it rejects, so read
refusals word for word.

- [ ] `[extension]` has `id`, `name`, `version`. `id` is 1–100 characters
      of `a-z 0-9 . - _`, does not start with `.`, and never changes.
- [ ] `version` is exactly `major.minor.patch` (`1.2.0`). Not `1.2`, and
      not `1.2.0-beta.1`, or updates are never offered.
- [ ] `min-lumi-version` is exactly `major.minor.patch`, and at least the
      highest "Needs Lumi X" of anything you declare or call. The SDK 0.3
      floor is `1.25.0`.
- [ ] `capabilities` lists only what the code calls (`[]` is fine). Missing
      one fails at call time, by name. Extra ones cost trust on the review
      sheet.
- [ ] `events = [...]` is a key of `[extension]`, and every name in it has
      its capability (see the `events` row in the manifest docs). An unknown
      name refuses the manifest.
- [ ] Every `[[command]]` and `[[node]]` has `name` and `label`. Node names
      use only letters, digits, `-` and `_`, and never change.
- [ ] Field `kind`s are from the docs' list. `min`/`max`/`step` are only on
      `number`/`slider`. No `multiselect` in `[[node.params]]`. `default` is a
      string, except for `multiselect`.
- [ ] Every `path`/`page`/`icon` file under `ui/` ships in the package.
- [ ] `[[shortcut]]` keys include `cmd`, `alt` or `ctrl` (or are a
      `tap+…` of two or more modifiers). One per command.
- [ ] Store-bound: `CHANGELOG.md` has a newest `## <version>` section that
      matches `version`, and `Cargo.toml`/`Cargo.lock` carry the same
      version.

## Capabilities (summary)

The full table, with what each one unlocks and what the review sheet says, is
at https://docs.lumikeys.app/extensions/manifest#capabilities. Per-function
costs are at https://docs.lumikeys.app/extensions/sdk#what-each-call-costs.

| Capability | For |
|---|---|
| `accessibility` | `selection()`, `selection_editable()` |
| `clipboard` | read/write the clipboard, `drag`; the ⌘C fallback in `selection()` |
| `input` | `paste()`, `replace_selection*`, `insert_at_caret` (with `accessibility`, and `clipboard` for paste) |
| `clipboard-history` | the `clipboard` / `clipboard-ocr` events |
| `applications` | `open_url()` when nobody pressed anything (event, lifecycle, flow node) |
| `network` | `fetch()`; web addresses in `open_url()` without a press |
| `config` | `lumi::config` (reads shortcuts, snippets, settings) |
| `screen` | `lumi::screen`, `ocr::read` of the screen (1.30.0+) |
| `snippets` | `lumi::snippets` (1.31.0) |
| `menu` / `menu-bar-item` | rows in Lumi's menu (1.33.0) / an item of your own in the menu bar (1.61.0) |
| `launcher` | an app of your own in Applications, `[launcher]` (1.89.0) |
| `preload` | windows/panels loaded ahead (1.45.0) |
| `selection-watch` | `selection` / `keyboard-selection` events (1.47.0) |
| `ai` | `lumi::ai`, `[[agent]]` (1.52.0) |
| `speech` | `lumi::transcribe` (1.64.0), `lumi::speak` (1.113.0) |
| `microphone`, `system-audio` | live audio sources; only beside `speech`, `keep-audio` or `audio-levels` |
| `voices`, `audio-levels`, `keep-audio` | remembered voices, loudness readings, `lumi::recordings` |
| `timers` | `lumi::timers` (1.59.0), `lumi::schedules` (1.60.0) |
| `time-zone` | `lumi::time_zone` (1.59.0) |
| `text-input` | `lumi::text_input` (1.61.0); not allowed with `network`, `ai` or `speech` |
| `front-app`, `away` | which app is in front (1.61.0); screen lock/sleep (1.81.0) |
| `microphone-use`, `microphone-sites`, `audio-output-use` | which apps use the mic / play audio |
| `calendar`, `reminders` | `lumi::calendar`, `lumi::reminders` (1.94.0, macOS 14) |
| `offer`, `sound`, `audio-devices` | offer cards, `lumi::sound`, `lumi::audio_devices` |
| `volumes`, `file-index` | disks, file-name scans (1.106.0) |
| `input-hold` | a page holding the keyboard (1.38.0) |

Everything else in the SDK (settings, storage, windows, alert, folders,
files…) needs no capability. `windows`, `files`, `system` and `shell` are
reserved and refused, and any other word is refused as unknown. Lumi Pro:
`lumi::license()` tells you the edition. The docs gate no capability on it.

## When an SDK function does not resolve

The docs describe the newest SDK. If `lumi::<something>` from the docs does
not compile, check which `lumi-extension-api` version `Cargo.lock` resolved
(`cargo tree -i lumi-extension-api`), run `cargo update -p lumi-extension-api`,
and look for the item in that version's docs (`cargo doc --open`). If the
published crate still lacks it, tell the person. Do not hand-write bindings.

## Limits and refusals that bite

From https://docs.lumikeys.app/extensions#how-a-run-works and the SDK page:

- **Every run is bounded:** 64 MiB memory, **15 s** wall clock (a `sleep`
  counts), **200 calls into Lumi** (refused calls count too), a 4 MiB answer,
  and **4 runs at once** per extension. A fifth run is refused, not queued.
  A window should send its next `call` only after the last one has answered.
- **No state between runs.** Each run starts a fresh instance. Use
  `[[settings]]` or `lumi::storage`. Past the 200-call allowance, `settings()`
  returns an empty object, so read settings early in a run.
- **Errors vs panics:** a panic is reported to the person as a crash with
  no detail, so return `Err(String)` with a sentence that says what to do.
  Error text is cut to 64 KiB. Errors from `on_lifecycle`/`on_event` are
  shown to nobody: read them with `lumi_extension_problems`, or ask the
  person to run the command that shows the same failure.
- **A failing run cancels what it started** (`transcribe::start`,
  `recordings::start`, `ai::start`, …). Once something is under way, return
  its id and report later problems in the answer.
- **Press-only calls:** `paste`, `copy_selection`, `replace_selection*`,
  `insert_at_caret`, `set_setting`, `open_settings`, `blob_save`,
  `folders::choose`, `ai::complete`/`start`, `transcribe::start` and others
  work only from a command, a menu bar row or one of your windows. They are
  refused from `on_event`, `on_lifecycle`, timers and flow nodes. Check the
  "only from a press" notes in the SDK page.
- **Panels open only from a press.** `open_window` on a panel from `on_event`
  or `on_lifecycle` is refused. The exceptions are the `selection` event (one
  `position = "selection"` panel) and overlays.
- **`Uninstalling` has 5 s and no windows.** Use `open_url` (needs
  `applications`, plus `network` for a web address).
- **`fetch`:** 10 s timeout, at most 5 redirects, 5 MiB response body (more
  is an error), and local network addresses are refused unless the person
  allows it in Settings. `lumi::Request` is at the crate's root; Lumi sends
  `User-Agent: Lumi` unless you set one. Check `answer.ok` and turn a status
  into a sentence.
- **`storage`:** key names are **not** encrypted (keep secrets in values),
  keys are 1–128 characters of `a-z 0-9 . - _`, a value is at most 1 MB, a
  blob from the component at most 4 MB, and the store at most 512 MB. `put`
  with `if_rev` can return `PutError::Conflict`: re-read and retry. Needs
  Lumi 1.25.0.
- **Timers fire 30 s ahead at the soonest:** a shorter `When::After` is set
  30 s ahead, and `Repeat::Every` is at least 30 s. Wait that long before
  reading what a timer did. A timer can be told twice: skip a `fired.at`
  that is not newer than the last one you kept.
- **The clock is UTC** inside the component, with no time zone data. Use
  `time-zone`, timers' `Clock`, or `blob_save_dated` for local times.
- **Window pages:** the CSP forbids inline `<script>` and `eval` (so no
  dev bundles), and the page has no network. Ask the component through
  `POST /__lumi__/call` and its `run_ui`. A `call` is an ordinary run with
  the same limits.
- **Package:** `extension.wasm` at most 48 MiB, `manifest.toml` at most
  256 KiB, `icon.svg` at most 64 KiB, `ui/` at most 200 files of 5 MiB each
  (24 MiB total), the whole package at most 64 MiB. `ui/` paths use only
  `A-Z a-z 0-9 . - _`. A precompiled `.cwasm` is refused.
- **Flow nodes** answer a JSON array. An empty array ends that branch.

## Publishing

The store builds from source and signs the package itself. You never
upload a binary. Submit a PR to `github.com/thiennguyen93/lumi-store` that
adds your public repo as a submodule under `ext/<id>` plus an
`extensions.toml` entry. A framework front end goes in a `web` directory
that the store builds. Never commit a built bundle. Follow
https://docs.lumikeys.app/extensions/publishing and this repo's README.
