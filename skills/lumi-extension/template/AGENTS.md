# Agent guide: this Lumi extension

A Lumi extension: a Rust crate built as a WebAssembly component
(`wasm32-wasip2`) plus `manifest.toml`, shipped as `<id>.tar.gz`.

Docs (source of truth; append `.md` to any page for markdown):
https://docs.lumikeys.app/extensions, `/extensions/manifest`,
`/extensions/sdk`, `/extensions/windows`, `/extensions/agent`,
`/extensions/publishing`. The whole site is at
https://docs.lumikeys.app/llms-full.txt. Check a function's signature, its
capability and its "Needs Lumi" version there before you use it.

## Layout

- `Cargo.toml`: a `cdylib` crate that depends on `lumi-extension-api = "0.3"`.
- `src/lib.rs`: implements `lumi::Guest` (`run_command`, `run_node`, `run_ui`,
  `on_lifecycle`, `on_event`) and calls `lumi::register!` once.
- `manifest.toml`: identity, capabilities, and every command, node,
  setting and window the code handles.
- `ui/` (optional): HTML, CSS and JS for windows and pages. `icon.svg` and
  `CHANGELOG.md` are optional and go beside the manifest.
- `scripts/package.sh`: builds and packs `<id>.tar.gz`.

## Build and package

```bash
rustup target add wasm32-wasip2                # once
cargo build --release --target wasm32-wasip2   # build only
bash scripts/package.sh                        # build + <id>.tar.gz, prints its absolute path
```

`package.sh` reads the id from `[extension]` in `manifest.toml` and the crate
name from `Cargo.toml`. It honours `CARGO_TARGET_DIR`.

## Install and test

- With the Lumi MCP tools, call `lumi_extension_install` with `file` set to
  the absolute `.tar.gz` path. The person must press Install on Lumi's
  review sheet. Then call `lumi_extensions_list`, `lumi_extension_set_on`
  (if it is off), and `lumi_extension_run` (`id`, `command`, `params`).
  After any failure, call `lumi_extension_problems` (`id`) if it is
  available.
- Without MCP, drag the `.tar.gz` onto Lumi **Settings → Extensions** (or
  use **Install from file…** on the Installed tab), bind the command to a
  shortcut, and press it.

"Not signed" on the review sheet is expected for a local build.

## Rules

- Declare every capability the code calls, and nothing more (`[]` is fine).
  A missing one is refused by name at call time.
- Params reach `run_command` as a JSON object of strings; check required
  ones in code too. Recipes for storage, timers, windows and fetch:
  `references/recipes.md` in the skill.
- Keep `version` as `major.minor.patch`, and keep it the same in
  `manifest.toml` and `Cargo.toml`. Never change `id`.
- Raise `min-lumi-version` to the newest "Needs Lumi" of what you use.
- Return `Err(String)` and never panic. A run has 15 s, 64 MiB, 200 calls
  into Lumi, and keeps no memory between runs (use settings or
  `lumi::storage`).
- Do not commit `target/` or `*.tar.gz`.
