# gonhanh-core, with its word lists baked at build time

The core of [Gõ Nhanh](https://github.com/khaphanspace/gonhanh.org) at commit
`968c1f4e559ff84af799522eb24c2899562a8f88` — `core/src`, `core/Cargo.toml` and
the repository's `LICENSE` — with one change: the Vietnamese, keep and English
word lists are no longer parsed into a `HashSet` on first use (`LazyLock`).
`build.rs` sorts them into static arrays at build time, and a lookup is a
binary search. What the engine answers is unchanged; its 991 tests pass as
they do upstream.

Why: Lumi runs this extension in a fresh instance for every key, so the lazy
sets were rebuilt on every key — about 2 ms of the run. Baked, a key takes
about 0.1 ms (measured 2026-12-11, Lumi's `typed_through_a_component_on_disk`
in a release build, same text and settings, identical output).

`../../Cargo.toml` swaps this copy in for the git dependency with `[patch]`.
The change is offered upstream; once Gõ Nhanh carries it, drop this folder and
the `[patch]`, and pin the dependency to that commit.
