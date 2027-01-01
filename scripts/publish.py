#!/usr/bin/env python3
"""Build, check, sign and index every listed extension.

The pipeline the README promises, in one file CI and a maintainer's
laptop run identically:

  extensions.toml -> for each entry:
      cargo build --target wasm32-wasip2 (from the pinned submodule)
      pnpm build of the entry's web/ into ui/, when the entry has one
      validate manifest.toml (the checks Lumi's installer re-runs)
      validate CHANGELOG.md (a section for the version it ships)
      pack manifest.toml + extension.wasm into a reproducible .tar.gz
      minisign the tarball with the store key
      -- or, for a version the store already serves, the package and
         signature it was first published as (`carried`)
  -> dist/extensions/{index.json, categories.json, *.tar.gz, *.tar.gz.sig}

`--check` runs everything up to the signature and stops there: every
entry is validated, built from source and packed, and nothing is signed
or indexed. It is what a pull request runs, in a job that holds no
secret — see `.github/workflows/check.yml`.

CI publishes in two halves, and the split is the security design rather
than tidiness. `cargo build` runs a submission's `build.rs` and proc
macros, and those of every crate it depends on, so the job that builds
must hold nothing worth stealing — and the job that signs must run
nothing it did not review:

  --list              the listed ids, for the build matrix, and the
                      private ones among them (see below)
  --path ID           where an entry's source lives, for a workflow step
  --build ID OUT      validate and build one entry; write OUT/extension.wasm,
                      plus OUT/ui/ for an entry with a web/ build, and
                      nothing else (no key, read-only token, one entry per
                      runner, so one submission's build cannot touch
                      another's output)
  --sign-built DIR    for every listed entry, take DIR/wasm-<id>/extension.wasm
                      (and DIR/wasm-<id>/ui/ for a web entry) and nothing
                      else from the build; pack the manifest and icon from
                      the reviewed source here; sign; index

What a build *compiles* is the one thing that crosses from the untrusted
half — a package whose manifest came out of a build job could have been
rewritten by that build. The wasm is compiled from reviewed Rust; a web
entry's ui/ is compiled from reviewed TypeScript by `pnpm build`, and
crosses on the same terms: the author's code by definition, compiled on a
machine that holds nothing, held here to the installer's alphabet and
ceilings. A plain ui/ — hand-written, no build — is still packed from the
reviewed source, as before. A plain
`python3 scripts/publish.py` still does all of it in one process, for a
maintainer's laptop, where the key and the build share a machine anyway.

A `private = true` entry is first-party closed source: a private repo,
pinned as a submodule marked `update = none` in .gitmodules so a plain
recursive checkout skips it, and fetched with a read-only deploy key by
`scripts/fetch-private.sh` in each job that needs it. `--check` skips a
private entry whose source is not there — a fork's pull request gets no
secret to fetch it with — and says so; every other mode fails, because a
store published without it would drop it from the index.

Fail-loud doctrine throughout: a bad manifest, a missing wasm, an absent
signing key (with entries to sign) each stop the run with a sentence
naming the entry — a package that cannot be verified must never be the
one that quietly ships.

The validation here mirrors Lumi's own installer checks. Two
copies is a known cost, paid for not needing a Lumi checkout to publish;
the mirror is kept deliberately strict, and drift shows up as CI green /
install refused — which the sample extension, once listed, turns into a
CI-time signal.
"""

import hashlib
import html
import io
import json
import math
import os
import re
import subprocess
import sys
import tarfile
import tomllib
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "extensions"
BUILD = ROOT / "build"

BASE_URL = os.environ.get(
    "BASE_URL", "https://thiennguyen93.github.io/lumi-store/extensions"
).rstrip("/")
KEY_FILE = os.environ.get("STORE_KEY_FILE", "")
# The store as it is served now: the gh-pages branch's `extensions/`, as
# publish.yml and check.yml unpack it. Unset on a laptop, where nothing is
# carried and nothing is held to it.
PUBLISHED_DIR = os.environ.get("PUBLISHED_DIR", "")

# What Lumi lets an extension declare.
CAPABILITIES = {
    "accessibility", "applications", "clipboard", "clipboard-history", "config", "input", "network",
    # Lumi 1.30: the `screen` interface (capture, and a person's area drag).
    "screen",
    # Lumi 1.31: the `snippets` interface (is this text a trigger; expand it).
    "snippets",
    # Lumi 1.33: the `menu` interface (rows of its own in the menu bar menu).
    "menu",
    # Lumi 1.61: the `menu-bar-item` interface (an item of its own in the
    # menu bar, beside Lumi's icon).
    "menu-bar-item",
    # Lumi 1.38: a page's `/__lumi__/input-hold` (hold every key, and the
    # pointer if asked, for a while).
    "input-hold",
    # Lumi 1.45: a kept panel loaded ahead, out of sight, from launch
    # (`[[window]] preload`, `ui.preload-enabled`).
    "preload",
    # Lumi 1.47: the text the person selects with the mouse in any app, as
    # they select it (the `selection` event), and one panel beside it.
    "selection-watch",
    # Lumi 1.52: the `ai` interface (the models the person set up in Lumi;
    # Lumi asks them before text leaves the Mac).
    "ai",
    # Lumi 1.59: the `timers` interface (the extension's code run at times
    # it sets, with its windows closed and after Lumi restarts).
    "timers",
    # Lumi 1.59: the `time-zone` interface (this Mac's zone and its offset at
    # any moment).
    "time-zone",
    # Lumi 1.60: the `text-input` interface (every key typed in any app, in a
    # sealed run that answers how the word changes). Never beside `network`
    # or `ai`, and only from a public source (`check_open_source`).
    "text-input",
    # Lumi 1.60: the `front-app` event (which app is in front, as the person
    # moves between them).
    "front-app",
    # Lumi 1.64: the `transcribe` interface (speech turned into text by the
    # speech model the person set up in Lumi), and the two sources it hears
    # live, each declared only beside `speech`; and `voices`, remembering
    # who is speaking and naming them, declared only beside it too; and
    # `audio-levels`, told how loud what is heard is, for drawing it; and
    # `keep-audio` (Lumi 1.65), what a source hears made into an audio file
    # of the extension's own — with no `speech` needed, so the two sources
    # and `audio-levels` stand beside either. From Lumi 1.73 `audio-levels`
    # hears too — what Lumi itself plays, alone, and the two sources for how
    # loud — so it stands alone and the sources may stand beside it.
    "speech", "microphone", "system-audio", "voices", "audio-levels", "keep-audio",
    # Lumi 1.65: the `microphone-use` interface and event (which apps have a
    # microphone open, never what they hear), `microphone-sites` (the site an
    # app using one shows, by host — declared only beside `microphone-use`),
    # and the `offer` interface (a line and a button Lumi draws, from a run
    # nobody pressed, the press running one of the extension's commands).
    "microphone-use", "microphone-sites", "offer",
    # Lumi 1.74: the `sound` interface (a file the package carries or a blob
    # of the extension's, played by Lumi from any run, any length) and the
    # `sound-ended` event.
    "sound",
    # Lumi 1.77: the `audio-devices` interface and event (the Mac's sound
    # devices, and holding one's input muted until the extension lets go,
    # Lumi putting it back).
    "audio-devices",
    # Lumi 1.81: the `away` event (the screen locked, the Mac or its screens
    # asleep, another user switched in, and each way back).
    "away",
    # Lumi 1.89: the `launcher` interface and an app of the extension's own
    # in Applications, described by `[launcher]` (`check_launcher`).
    "launcher",
    # Lumi 1.94: the `calendar` interface and event (the person's events and
    # who is invited, never their notes) and the `reminders` interface and
    # event (reminders added to the person's lists) — each only with the
    # extension's own grant (`grants`).
    "calendar", "reminders",
    # Lumi 1.102: the `audio-output-use` interface and event (which apps are
    # playing audio, never what they play) — `microphone-use`'s twin, for
    # output.
    "audio-output-use",
    # Lumi 1.106: the `volumes` interface and event (the Mac's disks, how full
    # they are and their local snapshots — never a file on them), and
    # `file-index` (what Lumi's scans read: names, sizes, dates and kinds of
    # files, never their contents), which brings `volumes` (`holding`).
    "volumes", "file-index",
    # Lumi 1.121: the `suggestions` interface (rows beside the caret for a word
    # typed after a character of the extension's, in a sealed run told that word
    # and nothing else), described by `[suggestions]` (`check_suggestions`).
    # Beside `network` or not: the review of what is listed is the guard.
    "suggestions",
    # Lumi 1.122: the `focus-area` event (which of the places the manifest
    # names the keyboard is in, and in which app), described by
    # `[[focus-area]]` (`check_focus_areas`).
    "focus-area",
}
# What Lumi sends through `on-event`, and the capability hearing each costs —
# `manifest::Event::needs`, `None` for one that costs none. Checked one way
# only, as Lumi checks it: an event without its capability is refused, the
# capability alone is not.
EVENTS = {
    "clipboard": "clipboard-history",
    "clipboard-ocr": "clipboard-history",
    # Lumi 1.36: Lumi taking a picture of the screen for itself (Copy Text
    # from Screen), at its start and its end.
    "screen-capture": "screen",
    # Lumi 1.37: one of the extension's own windows leaving the screen for
    # good. Only about its own window, so no capability.
    "window-closed": None,
    # Lumi 1.44: the extension's rows in Lumi's menu bar menu shown or hidden
    # on its Permissions sheet — the one switch the extension moves too.
    "menu-shown": "menu",
    # Lumi 1.61: the extension's own item in the menu bar shown or hidden on
    # its Permissions sheet — `menu-shown`'s twin.
    "menu-bar-item-shown": "menu-bar-item",
    # Lumi 1.65: the apps using a microphone changing, the whole set each time.
    "microphone-use": "microphone-use",
    # Lumi 1.45: loading the extension's panels ahead turned on or off on its
    # Permissions sheet.
    "preload-enabled": "preload",
    # Lumi 1.47: a selection made with the mouse in any app, and the switch
    # over hearing them turned on or off on the Permissions sheet.
    "selection": "selection-watch",
    "selection-watching": "selection-watch",
    # Lumi 1.50: a selection made with the keyboard, once it rests.
    "keyboard-selection": "selection-watch",
    # Lumi 1.59: one of the extension's own timers coming due.
    "timer": "timers",
    # Lumi 1.60: one of the extension's own schedules (a cron expression)
    # coming due — `timers`' word, the same power.
    "schedule": "timers",
    # Lumi 1.59: this Mac's time zone changing.
    "time-zone": "time-zone",
    # Lumi 1.60: a key typed in any app while Lumi types through the
    # extension, and the switch over that moved by somebody else.
    "text-input": "text-input",
    "text-input-enabled": "text-input",
    # Lumi 1.121: a word that wants rows, and which of them was chosen.
    "suggest": "suggestions",
    "suggestion-chosen": "suggestions",
    # Lumi 1.60: the app in front changing.
    "front-app": "front-app",
    # Lumi 1.122: the keyboard moving to another of the extension's places.
    "focus-area": "focus-area",
    # Lumi 1.74: one of the extension's own sounds coming to its end or
    # being stopped.
    "sound-ended": "sound",
    # Lumi 1.77: the Mac's sound devices changing, the whole set each time.
    "audio-devices": "audio-devices",
    # Lumi 1.81: the person stepping away from the Mac, and back.
    "away": "away",
    # Lumi 1.89: the extension's app in Applications put there or taken away
    # on its Permissions sheet — `menu-shown`'s twin for the launcher switch.
    "launcher-shown": "launcher",
    # Lumi 1.94: something on the calendars, or in Reminders, changing.
    "calendar-changed": "calendar",
    "reminders-changed": "reminders",
    # Lumi 1.102: the apps playing audio changing, the whole set each time;
    # and the extension's kept press (`offer.keep`) ending — run, or not —
    # told once by its id.
    "audio-output-use": "audio-output-use",
    "kept-press": "offer",
    # Lumi 1.103: what Lumi cut short of the extension's own tasks — a
    # switch-off or a quit — told at the switch back on or the next launch.
    # Only the ids of its own tasks, so no capability: `window-closed`'s
    # reasoning.
    "interrupted": None,
    # Lumi 1.106: the Mac's disks changing, the whole set each time; and one
    # of the extension's own scans moving on or ending.
    "volumes-changed": "volumes",
    "scan": "file-index",
}
PARAM_KINDS = {
    "text", "textarea", "number", "bool", "select", "segmented", "slider",
    "template", "app", "keys", "multiselect",
}
# The kinds whose value is one or more of their options.
CHOICE_KINDS = {"select", "segmented", "multiselect"}
# `manifest::MAX_COPIES`: the most copies one `[[window]]` may have.
MAX_COPIES = 32
# `manifest::MAX_APP_NAME`: the most characters a window's `app-name` holds,
# and the name of the extension's app in Applications (`app_name_refusal`).
MAX_APP_NAME = 32
# Lowercase only, as Lumi's `manifest::is_valid_id` is: the id is a
# directory name on a case-insensitive filesystem, and a second spelling of
# an installed id was a takeover of its directory.
#
# Both end in `\Z`, never `$`: Python's `$` also matches before a final
# newline, so "card\n" passed here while Lumi, which asks every character
# (`is_valid_id`, and each window, node, page, sheet and folder name),
# refuses it. In the pattern rather than at each caller, so a new caller
# using `match` cannot reopen it.
ID_RE = re.compile(r"^[a-z0-9._-]{1,100}\Z")
NAME_RE = re.compile(r"^[A-Za-z0-9_-]+\Z")
def suggested_key_problem(text):
    """`manifest::suggested_accelerator`'s refusals, word for word: a
    `[[command]] suggested-key` like "cmd+shift+c"."""
    parts = [p.strip().lower() for p in text.split("+")]
    key, mods = parts[-1], parts[:-1]
    known = {"ctrl", "control", "alt", "opt", "option", "shift", "cmd", "command"}
    for part in mods:
        if part not in known:
            return f"the suggested key \"{text}\" has \"{part}\" — use cmd, alt, ctrl and shift"
    ok_key = (
        (len(key) == 1 and (key.isascii() and (key.islower() or key.isdigit())))
        or key == "space"
        or (key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12)
    )
    if not ok_key:
        return f"the suggested key \"{text}\" ends in \"{key}\" — a letter, a digit, space or F1–F12"
    if not any(m in mods for m in ("ctrl", "control", "alt", "opt", "option", "cmd", "command")):
        return (f"the suggested key \"{text}\" needs cmd, alt or ctrl — a global shortcut without one "
                "would take that key away from typing")
    return None


# A command icon that is not an .svg is a Lucide name: lowercase words and
# digits joined by single hyphens — Lumi's `manifest::command_icon`.
LUCIDE_RE = re.compile(r"^(?=.{1,64}$)[a-z0-9]+(-[a-z0-9]+)*$")
# Mirrors the installer's ui-path alphabet and ceilings: what CI packs
# is exactly what the installer will accept, so drift shows up here as a
# failed publish instead of there as a refused install.
UI_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
# The installer's cap on extension.wasm, and the component-model header a
# built component starts with: magic, then version 0x0d and layer 0x01.
# Asked of what a build job hands the signing job, which trusts nothing
# about it beyond those two facts.
MAX_WASM = 48 * 1024 * 1024
COMPONENT_HEADER = b"\x00asm\x0d\x00\x01\x00"
# Lumi's `manifest::MAX_PAGES`, `MAX_PAGE_LABEL` and `RESERVED_PAGE_LABELS`:
# how many [[page]] tabs fit, how long a tab's label may be, and the four
# labels that are Lumi's own tabs — Shortcuts is the tab Lumi draws for
# [[shortcut]], reserved whether or not a manifest declares one.
MAX_PAGES = 4
MAX_PAGE_LABEL = 24
# Lumi's `manifest::MAX_SHEETS`: how many [[sheet]]s one extension declares.
MAX_SHEETS = 4
# `ext::manifest`'s MAX_FOLDERS, MAX_FOLDER_NAME and MAX_FOLDER_LABEL.
# `ext::manifest::PanelPosition::parse`'s words.
PANEL_POSITIONS = (
    "", "cursor", "center", "top-left", "top-right", "bottom-left", "bottom-right", "selection", "menu-bar-item",
    "window",
)
MAX_FOLDERS = 8
MAX_FOLDER_NAME = 64
MAX_FOLDER_LABEL = 60
# Lumi's own tabs (`ext::manifest::BuiltinTab`), word → default label. One
# table, as in Lumi: `[tabs.<word>]` may rename, hide or page any of them,
# and every default label is reserved from a [[page]]. A tab Lumi adds is a
# line here.
BUILTIN_TABS = {
    "about": "About",
    "settings": "Settings",
    "shortcuts": "Shortcuts",
    "changelog": "Changelog",
}
RESERVED_PAGE_LABELS = {label.lower() for label in BUILTIN_TABS.values()} | {"permissions"}
MAX_ICON = 64 * 1024
# The store's shelves: an entry's `category` in extensions.toml is one of
# these, and Lumi's Extension Store filters Discover by them. The store's
# word rather than the author's, like `featured` and `beta` — all three are
# decided in review, which is why none is a manifest key. `beta` in
# particular is a word about the extension, not a version: it is lifted by
# deleting the line, with no release, and versions stay plain
# `major.minor.patch`, which is all Lumi's update check compares
# (`manifest::parse_triplet` refuses a `-beta.1` suffix, so a pre-release
# version would never be offered an update).
CATEGORIES = ["Productivity", "Writing", "Windows", "Design", "Developer", "Utilities"]


def categories_json() -> str:
    """`categories.json`, published beside the index: the shelves in the
    order Lumi's Discover shows them — this list's order, so reordering
    `CATEGORIES` is how the store reorders Discover, with no Lumi release.
    A file of its own because the index is a bare array every Lumi parses."""
    return json.dumps(CATEGORIES, indent=2) + "\n"
# `[extension] screenshots`: a few pictures for the extension's page in
# Lumi's Extension Store. Store-only — Lumi's manifest reader ignores the
# key — so the ceilings are the store's: few enough to download on a
# page open, small enough that Lumi can hand each one to its webview
# inline (it serves them as data: URIs; the CSP takes no remote images).
# Lumi's page shows any number, in a strip that scrolls and a lightbox.
MAX_SCREENSHOTS = 8
MAX_SCREENSHOT = 1024 * 1024
SCREENSHOT_KINDS = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg"}
# `[extension] video`: one demo video for the extension's page, as a link
# to it on YouTube. Store-only, like the screenshots. The index carries the
# video's id, never the link the author wrote: each reader builds the one
# URL it trusts — the watch page Lumi opens in the browser, the no-cookie
# player lumikeys.app embeds — out of eleven characters it can check,
# rather than parsing somebody's URL a second time. And the picture it is
# drawn with is fetched here, once, and published beside the package like
# a screenshot, so a store page opened in Lumi asks nothing of YouTube:
# Lumi talks to the store's host and no other until somebody presses play.
VIDEO_HOSTS = {"youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com"}
YOUTUBE_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
# YouTube's own pictures of a video, largest first. `maxresdefault` exists
# only for a video uploaded in HD, and is the one made at 16:9 without
# bars; the other two are letterboxed into 4:3 and are the fallback, not a
# choice. A 404 on every one is a video that is not there — which is how a
# mistyped link fails the pull request instead of shipping a dead tile.
VIDEO_POSTERS = ["maxresdefault", "sddefault", "hqdefault"]
# Store media: the cover and the preview clip Lumi's Discover draws for an
# extension in its featured hero — store-owned, like `featured` itself, so
# they live in this repository (`store-media/<id>/<slot>/`), not in the
# extension's, and changing them never needs a new version of the package.
# One set per *slot* (`store-media/slots.json`): one place in one of Lumi's
# UI kits at one size. A new kit or a redesigned store adds a slot and never
# changes one, so the media a shipped Lumi asks for stays what it was made
# for; each Lumi asks only for the slots it draws. Files a slot may hold:
#   cover.png | cover.jpg   the picture, exactly the slot's cover size
#   preview.mp4             optional: the clip played in place of the
#                           picture when somebody presses play
#   preview.focus.json      optional, with a preview: where the action is
#                           in the clip over time, for the pane beside it
def media_dir() -> Path:
    """`store-media/`, under whatever ROOT is now (tests point ROOT elsewhere)."""
    return ROOT / "store-media"


MEDIA_FILES = {
    "cover.png": ("cover", "png"),
    "cover.jpg": ("cover", "jpg"),
    "preview.mp4": ("preview", "mp4"),
    "preview.focus.json": ("focus", "json"),
}
MAX_FOCUS = 64 * 1024
# `STORE.md` beside the manifest: the longer words for the extension's
# page in Lumi's Extension Store, in the small markdown Lumi draws
# (headings, lists, emphasis, code, https links). Store-only, like the
# screenshots — Lumi's installer never reads it. Lumi downloads it on a
# page open, so it is held to a page's worth of text.
MAX_DETAILS = 16 * 1024
# `CHANGELOG.md` beside the manifest: required, one `## <version>` section
# per release, the newest on top and equal to the manifest's `version` —
# so a bump without notes, or notes without a bump, fails the PR. The
# author's words, for developers; store-only like STORE.md. The source
# keeps the whole history and the store publishes it twice: the newest
# few as `changelog`, since Lumi downloads them on a page open and every
# shipped Lumi refuses one over 48 KB (`MAX_CHANGELOG` in its store.rs),
# and every release as `history`, for lumikeys.app's What's new — which
# showed Meeting Notes from 0.11.0 when its first was 0.1.0, because the
# trimmed file was the only one published (2026-11-25).
MAX_CHANGELOG_SOURCE = 256 * 1024
MAX_CHANGE_NOTES = 4 * 1024
MAX_CHANGES = 32 * 1024
MAX_CHANGES_VERSIONS = 20
# The headings Keep a Changelog, release-please, git-cliff and changesets
# write, so whatever an author already uses is accepted as it is:
# `## 1.2.0`, `## v1.2.0`, `## [1.2.0] - 2026-09-30`,
# `## [1.2.0](https://…) (2026-09-30)`, `## 1.2.0 (2026-09-30)`.
#
# These five are Lumi's `ext::changelog` patterns, spelled as Lumi spells
# them: `[0-9]`, never `\d`, which in a Python str pattern matches any
# Unicode digit ("١", "٣"), so "١.0.0" passed here while Lumi refuses it; and
# `\Z`, never `$`, which in Python also matches before a final newline,
# where Rust's `$` is the end of the text.
VERSION_HEADING_RE = re.compile(
    r"^##\s+\[?v?(?P<version>[0-9][^\]\s()]*)\]?(?:\([^)]*\))?"
    r"(?:\s+(?:[-–—]\s*)?\(?(?P<date>[^)\s]+)\)?)?\s*\Z"
)
UNRELEASED_HEADING_RE = re.compile(r"^##\s+\[?unreleased\]?\s*\Z", re.IGNORECASE)
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?\Z")
# What a manifest may ship as: SEMVER_RE with no pre-release (`check_manifest`).
RELEASE_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
# `release-notes/<id>.json` at the root: the store's own short summary of
# each version, in English and Vietnamese, for Lumi's update list and the
# website. The store's words rather than the author's, like `category` —
# proposed as a PR after a release merges, edited there like any other
# file. The shape is Lumi's "What's new" envelope (`lumi_notes`), so one
# reader serves both; the limits are that reader's.
RELEASE_NOTES_DIR = ROOT / "release-notes"
# The file holds a summary for every version `history` publishes, so it
# grows with the history, bounded only by MAX_CHANGELOG_SOURCE. It was
# held to MAX_CHANGES * 4 (128 KB) while the bot that writes it kept 20
# summaries an extension; keeping one per version (Lumi's
# scripts/store-release-notes.mjs, 2026-11-26) puts Clipboard's 113
# versions at about 91 KB, a summary being about 0.9 KB, so that ceiling
# would have refused the whole proposal some forty releases on. The file
# itself is read only here; a reader downloads `history`, which carries
# each summary beside its notes, so this bounds a hand-edit and not a
# page.
MAX_RELEASE_NOTES = 512 * 1024
SUMMARY_ENVELOPE = 1
SUMMARY_LOCALES = ["en", "vi"]
MAX_SUMMARY_HEADLINE = 70
MAX_SUMMARY_ITEM = 110
MAX_SUMMARY_ITEMS = 6
# Plain sentences only: the reader draws each field as text, and anything
# that looks like markup or a link is a summary that quoted its input.
SUMMARY_NOT_PLAIN = [
    (re.compile(r"https?://|\]\("), "a link"),
    (re.compile(r"<[a-z/][^>]*>", re.IGNORECASE), "an HTML tag"),
    (re.compile(r"\*\*|`|^#|^[-*•]\s"), "markdown formatting"),
]
MAX_UI_FILE = 5 * 1024 * 1024
MAX_UI_FILES = 200
MAX_UI_TOTAL = 24 * 1024 * 1024


def is_valid_ui_path(path: str) -> bool:
    if not path or len(path) > 512 or "\\" in path:
        return False
    return all(
        segment
        and not segment.startswith(".")
        and segment != "__lumi__"
        # `fullmatch`, not `match`: the pattern's `$` also matches before a
        # trailing newline, so "index.html\n" passed here while Lumi, which
        # asks every character, refuses it.
        and UI_SEGMENT_RE.fullmatch(segment)
        for segment in path.split("/")
    )


# The Lumi that first runs a held command in pairs (`hold = true`).
HOLD_SINCE = (1, 79, 0)

# The Lumi that first draws an extension's overlay (`kind = "overlay"`). An
# older Lumi refuses the kind, so the package would be offered to it and fail
# at install: a manifest declaring one names this floor.
OVERLAY_SINCE = (1, 79, 0)

# The Lumi that first stands a panel beside another window across it, to its
# right or left (`anchor` side "trailing" or "leading") — a submenu beside its
# menu. An older Lumi refuses both words, so the package would be offered to
# it and fail at install: a manifest saying either names this floor.
ACROSS_SINCE = (1, 90, 0)

# The Lumi that first stands a panel beside whichever of several windows
# asked for it (`anchor = { window = ["settings", "main"] }`). An older Lumi
# refuses a list where it reads one name, so the package would be offered to
# it and fail at install: a manifest listing several names this floor.
BESIDE_SEVERAL_SINCE = (1, 93, 0)


def beside_names(anchor) -> list[str]:
    """The windows a panel's `anchor.window` names, each trimmed: one name,
    or several from Lumi 1.93.0 (`manifest.rs`'s `RawBeside::names`); none
    for "" or []."""
    named = anchor.get("window") if isinstance(anchor, dict) else None
    if isinstance(named, list):
        return [str(one).strip() for one in named]
    named = str(named or "").strip()
    return [named] if named else []


# The Lumi that first knows the `calendar` and `reminders` capabilities and
# tells their events. An older Lumi refuses the words, so the package would be
# offered to it and fail at install: a manifest naming one names this floor.
CALENDAR_SINCE = (1, 94, 0)

# The Lumi that first tells the `away` event and knows its capability. An
# older Lumi refuses both words, so the package would be offered to it and
# fail at install: a manifest naming either names this floor.
AWAY_SINCE = (1, 81, 0)

# The Lumi that first knows the `audio-output-use` capability and tells its
# event, and tells `kept-press` (a press kept with `offer.keep` ending). An
# older Lumi refuses the words, so the package would be offered to it and
# fail at install: a manifest naming one names this floor.
KEPT_PRESS_SINCE = (1, 102, 0)

# The Lumi that first tells `interrupted` (what it cut short of an
# extension's tasks at a switch-off or a quit). An older Lumi refuses the
# word, so the package would be offered to it and fail at install: a
# manifest naming it names this floor.
INTERRUPTED_SINCE = (1, 103, 0)

# The Lumi that first knows the `volumes` and `file-index` capabilities and
# tells `volumes-changed` and `scan`. An older Lumi refuses the words, so the
# package would be offered to it and fail at install: a manifest naming one
# names this floor.
VOLUMES_SINCE = (1, 106, 0)


def holding(ext):
    """The capabilities an extension holds, as Lumi's `manifest::parse` puts
    them: what it declares, and `volumes` wherever it declares `file-index` —
    where the person's files are says which disks hold them."""
    words = set(ext.get("capabilities", []))
    if "file-index" in words:
        words.add("volumes")
    return words

# The Lumi that first reads `[switches]`, knows the `launcher` capability and
# its `[launcher]` table, and tells the `launcher-shown` event. An older Lumi
# refuses the capability and the event, and passes over both tables without a
# word — so a switch said only in `[switches]` would start wherever that Lumi
# starts it. A manifest saying any of them names this floor.
LAUNCHER_SINCE = (1, 89, 0)

# `manifest::Switch`: every switch Lumi keeps over an extension whose starting
# position a manifest may say, in `Switch::ALL`'s order — the order Lumi asks
# them in and lists them in. Each is (its word in `[switches]`, the capability
# it belongs to, the older `*-default` key read as an alias for it, or None
# for a switch born into the table). A switch Lumi adds is a line here.
SWITCHES = (
    ("preload", "preload", "preload-default"),
    ("selection-watch", "selection-watch", "selection-watch-default"),
    ("text-input", "text-input", "text-input-default"),
    ("launcher", "launcher", None),
)

# Rust's `char::is_whitespace` (Unicode's White_Space), which Lumi's
# `str::trim` and `split_whitespace` use. Not Python's `str.isspace`, which
# also counts U+001C–U+001F: Lumi keeps those in a name and refuses it as "has
# to be one line", so stripping them here would sign a name Lumi refuses.
RUST_WHITESPACE = (
    "\t\n\v\f\r \x85\xa0            "
    "    　"
)
RUST_WHITESPACE_RUN = re.compile(f"[{re.escape(RUST_WHITESPACE)}]+")


def rust_trim(text: str) -> str:
    """Rust's `str::trim`, by RUST_WHITESPACE."""
    return text.strip(RUST_WHITESPACE)


def folded_name(name: str) -> str:
    """`manifest::folded_name`: an extension's `name` as Lumi shows it where an
    application's name goes — folded onto one line and cut at MAX_APP_NAME
    characters with an ellipsis. The menu bar's bold name and the default name
    of the extension's app are both this, so the two never disagree."""
    folded = " ".join(word for word in RUST_WHITESPACE_RUN.split(name) if word)
    if len(folded) > MAX_APP_NAME:
        return folded[: MAX_APP_NAME - 1].rstrip(RUST_WHITESPACE) + "…"
    return folded


# The script a character is written in, for `script_mix`. Lumi asks the
# `unicode-script` crate (Unicode's Script property); Python's standard library
# has no such property, so the store reads it off the character's name, which
# for nearly every character starts with its script ("CYRILLIC SMALL LETTER
# A", "THAI CHARACTER KO KAI"). The names are `unicode_script::Script`'s
# `full_name`s, so a refusal names the scripts in Lumi's words.
SCRIPT_NAMES = (
    "Adlam Ahom Anatolian_Hieroglyphs Arabic Armenian Avestan Balinese Bamum Bassa_Vah Batak Bengali "
    "Beria_Erfe Bhaiksuki Bopomofo Brahmi Braille Buginese Buhid Canadian_Aboriginal Carian "
    "Caucasian_Albanian Chakma Cham Cherokee Chorasmian Coptic Cuneiform Cypriot Cypro_Minoan Cyrillic "
    "Deseret Devanagari Dives_Akuru Dogra Duployan Egyptian_Hieroglyphs Elbasan Elymaic Ethiopic Garay "
    "Georgian Glagolitic Gothic Grantha Greek Gujarati Gunjala_Gondi Gurmukhi Gurung_Khema Han Hangul "
    "Hanifi_Rohingya Hanunoo Hatran Hebrew Hiragana Imperial_Aramaic Inscriptional_Pahlavi "
    "Inscriptional_Parthian Javanese Jurchen Kaithi Kannada Katakana Kawi Kayah_Li Kharoshthi "
    "Khitan_Small_Script Khmer Khojki Khudawadi Kirat_Rai Lao Latin Lepcha Limbu Linear_A Linear_B Lisu "
    "Lycian Lydian Mahajani Makasar Malayalam Mandaic Manichaean Marchen Masaram_Gondi Medefaidrin "
    "Meetei_Mayek Mende_Kikakui Meroitic_Cursive Meroitic_Hieroglyphs Miao Modi Mongolian Mro Multani "
    "Myanmar Nabataean Nag_Mundari Nandinagari New_Tai_Lue Newa Nko Nushu Nyiakeng_Puachue_Hmong Ogham "
    "Ol_Chiki Ol_Onal Old_Hungarian Old_Italic Old_North_Arabian Old_Permic Old_Persian Old_Sogdian "
    "Old_South_Arabian Old_Turkic Old_Uyghur Oriya Osage Osmanya Pahawh_Hmong Palmyrene Pau_Cin_Hau "
    "Phags_Pa Phoenician Proto_Cuneiform Psalter_Pahlavi Rejang Runic Samaritan Saurashtra Seal Sharada "
    "Shavian Siddham Sidetic SignWriting Sinhala Sogdian Sora_Sompeng Soyombo Sundanese Sunuwar "
    "Syloti_Nagri Syriac Tagalog Tagbanwa Tai_Le Tai_Tham Tai_Viet Tai_Yo Takri Tamil Tangsa Tangut "
    "Telugu Thaana Thai Tibetan Tifinagh Tirhuta Todhri Tolong_Siki Toto Tulu_Tigalari Ugaritic Vai "
    "Vithkuqi Wancho Warang_Citi Yezidi Yi Zanabazar_Square"
).split()
# The first words of a character's name → its script, or None for a name that
# starts like a script's and is Common (shared by every script) in Unicode.
SCRIPT_BY_NAME = {name.upper().replace("_", " "): name for name in SCRIPT_NAMES if name != "Han"}
SCRIPT_BY_NAME.update({
    # Scripts whose characters are named otherwise than the script is.
    "CANADIAN SYLLABICS": "Canadian_Aboriginal",
    "EGYPTIAN HIEROGLYPH": "Egyptian_Hieroglyphs",
    "ANATOLIAN HIEROGLYPH": "Anatolian_Hieroglyphs",
    "MEROITIC HIEROGLYPHIC": "Meroitic_Hieroglyphs",
    "PHAGS-PA": "Phags_Pa",
    "TULU-TIGALARI": "Tulu_Tigalari",
    "CYPRO-MINOAN": "Cypro_Minoan",
    "CJK UNIFIED IDEOGRAPH": "Han",
    "CJK COMPATIBILITY IDEOGRAPH": "Han",
    "CJK RADICAL": "Han",
    "KANGXI RADICAL": "Han",
    "HANGZHOU NUMERAL": "Han",
    "IDEOGRAPHIC ITERATION": "Han",
    "IDEOGRAPHIC NUMBER": "Han",
    "YANGQIN SIGN": "Han",
    "VIETNAMESE ALTERNATE READING": "Han",
    "OLD CHINESE": "Han",
    "CHINESE SMALL": "Han",
    "HENTAIGANA": "Hiragana",
    "SQUARE HIRAGANA": "Hiragana",
    "CIRCLED KATAKANA": "Katakana",
    "PARENTHESIZED HANGUL": "Hangul",
    "CIRCLED HANGUL": "Hangul",
    "PARENTHESIZED KOREAN": "Hangul",
    "CIRCLED KOREAN": "Hangul",
    "ROMAN NUMERAL": "Latin",
    "SMALL ROMAN NUMERAL": "Latin",
    "ARABIC-INDIC": "Arabic",
    "EXTENDED ARABIC-INDIC": "Arabic",
    "RUMI": "Arabic",
    "GREEK MUSICAL": "Greek",
    # Named for a script, and Common or Inherited all the same.
    "COPTIC EPACT": None,
    "IDEOGRAPHIC ANNOTATION": None,
    "CYRILLIC DASIA": None,
    "CYRILLIC PSILI": None,
})
# Words a name puts before its script without changing it: FULLWIDTH LATIN
# CAPITAL LETTER A is Latin, HALFWIDTH KATAKANA LETTER A Katakana.
NAME_QUALIFIERS = ("FULLWIDTH ", "HALFWIDTH ", "MODIFIER LETTER ", "SUPERSCRIPT ", "SUBSCRIPT ", "VERTICAL ")
# The characters whose name says otherwise than their script, one by one:
# KELVIN SIGN is Latin, ARABIC COMMA is Common, ARABIC FATHA Inherited.
SCRIPT_OF_CHARACTER = {}
for _spans, _script in (
    ("00AA 00BA 212A 212B 2132 214E", "Latin"),
    ("2126 1018E", "Greek"),
    ("A673", "Cyrillic"),
    ("058D 058E", "Armenian"),
    ("060B FDFC", "Arabic"),
    ("02EA 02EB", "Bopomofo"),
    (
        "0374 0385 037E 0387 0605 060C 061B 061F 0640 064B-0655 0670 06DD 08E2 0951-0954 0964 0965 0E3F "
        "10FB 16EB-16ED 1802 1803 1805 271D 30FB A92E A9CF FF65 FF9E FF9F",
        None,
    ),
):
    for _span in _spans.split():
        _first, _, _last = _span.partition("-")
        for _point in range(int(_first, 16), int(_last or _first, 16) + 1):
            SCRIPT_OF_CHARACTER[chr(_point)] = _script
# UTS #31's Recommended scripts (Table 4), the ones a name may write beside
# Latin (`GeneralSecurityProfile::identifier_allowed`, for `script_mix`).
RECOMMENDED_SCRIPTS = {
    "Arabic", "Armenian", "Bengali", "Bopomofo", "Cyrillic", "Devanagari", "Ethiopic", "Georgian", "Greek",
    "Gujarati", "Gurmukhi", "Han", "Hangul", "Hebrew", "Hiragana", "Kannada", "Katakana", "Khmer", "Lao",
    "Latin", "Malayalam", "Myanmar", "Oriya", "Sinhala", "Tamil", "Telugu", "Thaana", "Thai", "Tibetan",
}
# UTS #39's moderately restrictive sets with Han: a name in any of them stands.
SCRIPTS_WITH_HAN = (
    {"Latin", "Han", "Hiragana", "Katakana"},
    {"Latin", "Han", "Bopomofo"},
    {"Latin", "Han", "Hangul"},
)


def script_of(letter: str):
    """The script `letter` is written in, by `unicode_script::Script`'s
    `full_name`, or None for one that is Common, Inherited or unknown — which
    `script_mix` leaves out, as Lumi does.

    Read off the character's name, so it is an approximation, measured
    (2026-11-18) against `unicode-script` 0.5.9 over every character Python
    3.15's database names (159,801): it agrees on all but eleven, and those
    eleven are characters Lumi gives a script and this reads as Common, so a
    name holding one could pass here and be refused by Lumi — six Avestan
    punctuation marks (U+10B3A–U+10B3F), three combining Greek musical marks
    (U+1D242–U+1D244) and two Latin modifier colons (U+10781, U+10782). Not
    one of them could pass for a letter of another script. A character newer
    than the Python running this has no name and reads as Common too: CI's
    Python is older than Lumi's Unicode, so a name using a letter of the
    newest Unicode versions is checked as though that letter were not
    there."""
    if letter in SCRIPT_OF_CHARACTER:
        return SCRIPT_OF_CHARACTER[letter]
    name = unicodedata.name(letter, "")
    if not name:
        return None
    # "CJK UNIFIED IDEOGRAPH-4E2D": the code point is part of the last word.
    name = re.sub(r"-[0-9A-F]{4,6}$", " X", name)
    combining = name.startswith("COMBINING ")
    if combining:
        name = name[len("COMBINING "):]
    modifier = name.startswith("MODIFIER LETTER ")
    while name.startswith(NAME_QUALIFIERS):
        name = next(name[len(word):] for word in NAME_QUALIFIERS if name.startswith(word))
    words = name.split(" ")
    # The longest run of first words that names a script, with a word after
    # it: SEAL is an emoji's whole name, and SEAL LETTER A a Seal letter.
    for count in range(min(4, len(words) - 1), 0, -1):
        head = " ".join(words[:count])
        if head in SCRIPT_BY_NAME:
            script = SCRIPT_BY_NAME[head]
            # COMBINING LATIN SMALL LETTER A is Inherited; COMBINING CYRILLIC
            # TITLO and COMBINING DEVANAGARI DIGIT ZERO are their scripts'.
            if combining and script in ("Latin", "Greek"):
                return None
            return script
    if combining:
        return None
    # MODIFIER LETTER SMALL H is Latin and MODIFIER LETTER SMALL BETA Greek:
    # the letter it is a modifier of says which. SQUARE APAATO (㌀) is
    # Katakana, as the letters it squares are.
    if modifier or name.startswith("SQUARE "):
        decomposed = unicodedata.normalize("NFKD", letter)
        if decomposed != letter:
            script = script_of(decomposed[0])
            if modifier or script == "Katakana":
                return script
        if modifier and words[0] in ("SMALL", "CAPITAL"):
            return "Latin"
    return None


def identifier_allowed(letter: str, script: str) -> bool:
    """`GeneralSecurityProfile::identifier_allowed` (UTS #39's Identifier_Status
    Allowed), approximated: a letter or mark of a Recommended script that
    NFKC leaves alone. `script_mix` asks it only of the letters written beside
    Latin, in the one script other than Latin a name may hold.

    Measured (2026-11-18) against `unicode-security` 0.1.3 over the 4,221
    characters of the 21 scripts where the answer can change a verdict
    (Arabic, Thai, Devanagari and the rest of RECOMMENDED_SCRIPTS other than
    Latin, Cyrillic, Greek and the scripts that stand beside Han): it allows
    825 archaic, liturgical and uncommon-use letters and marks Lumi does not
    — Ethiopic's and Georgian's old letters, Arabic's Quranic signs,
    Hebrew's cantillation — so a Latin name beside one of those passes here
    and is refused by Lumi; and it refuses every digit, number, punctuation
    mark and symbol, 116 of which Lumi allows (Arabic-Indic and Thai digits
    among them). The modern letters every living language in those scripts
    is written with agree. Exact would be Unicode's IdentifierStatus.txt for
    those scripts, 251 ranges, which the standard library does not carry."""
    return (
        script in RECOMMENDED_SCRIPTS
        and unicodedata.category(letter)[0] in "LM"
        and unicodedata.normalize("NFKC", letter) == letter
    )


def script_mix(name: str):
    """`manifest::script_mix`: Unicode's moderately restrictive level (UTS #39
    §5.2) asked of the scripts `name`'s letters are written in — None for a
    name that meets it, else the mix, in Lumi's words. Spaces, digits, marks
    and emoji (Common and Inherited) are left out; a name stands in one
    script, in Latin with Han and its companions, or in Latin beside one other
    Recommended script that is not Cyrillic or Greek, the two whose letters
    pass for Latin. A lookalike in one script ("Арр", all Cyrillic) passes:
    that is Lumi's skeleton comparison's to catch, against the apps on the
    Mac."""
    letters = [(letter, script_of(letter)) for letter in name]
    letters = [(letter, script) for letter, script in letters if script is not None]
    scripts = []
    for _, script in letters:
        if script not in scripts:
            scripts.append(script)
    if len(scripts) <= 1:
        return None
    if any(all(script in companions for script in scripts) for companions in SCRIPTS_WITH_HAN):
        return None
    if len(scripts) == 2 and "Latin" in scripts:
        other = scripts[1] if scripts[0] == "Latin" else scripts[0]
        recommended = all(identifier_allowed(letter, script) for letter, script in letters if script == other)
        if recommended and other not in ("Cyrillic", "Greek"):
            return None
    return (
        f"{' and '.join(scripts)} letters — a name may be in one script, or Latin beside one other "
        "(never Cyrillic or Greek, whose letters pass for Latin), or Latin with Han and its companions"
    )


def app_name_refusal(name: str):
    """`manifest::app_name_refusal`: what is wrong with a name the Mac shows as
    an application's — a window's `app-name`, the extension's app in
    Applications — or None. A phrase to follow the key's own name ("is
    empty"), so each caller says which key it was, and one rule for every such
    name, so two keys never accept different names."""
    if not name:
        return "is empty"
    # Rust's `char::is_control`: Unicode's Cc, a line break among them.
    if any(unicodedata.category(c) == "Cc" for c in name):
        return "has to be one line"
    if len(name) > MAX_APP_NAME:
        return f"is longer than {MAX_APP_NAME} characters"
    mix = script_mix(name)
    return f"mixes {mix}" if mix else None


def file_name_refusal(name: str):
    """`manifest::file_name_refusal`: why `name` cannot be the name of a bundle
    in a folder, or None. A `/` is a folder, a `:` is what Finder shows a `/`
    as, and a leading `.` hides the app from Finder and Spotlight alike."""
    if "/" in name:
        return "holds a /, which a file name cannot"
    if ":" in name:
        return "holds a :, which Finder shows as a /"
    if name.startswith("."):
        return "starts with a full stop, which hides a file from Finder and Spotlight"
    return None

# `manifest.rs`'s `overlay_refusal`, in its order: every key an overlay does
# not have — where Lumi places it, what takes the keyboard or the pointer,
# its chrome and size, a place the person left it, and `listed` — with how
# each is told said. `False` for the chrome switches, which default on; the
# rest are said by being there at all, except `remember-frame` and `restore`,
# said only when true, and `width` and `height`, only when not 0.
OVERLAY_REFUSED = (
    (("position",), "said"),
    (("anchor",), "said"),
    (("scroll",), "said"),
    (("modifier-keys", "modifier_keys"), "said"),
    (("all-desktops", "all_desktops"), "said"),
    (("material",), "text"),
    (("titlebar",), "text"),
    (("titlebar-height",), "said"),
    (("app-name", "app_name"), "said"),
    (("window-buttons",), "said"),
    (("focus",), "said"),
    (("overhang",), "said"),
    (("click-through", "click_through"), "said"),
    (("arrow",), "said"),
    (("width",), "nonzero"),
    (("height",), "nonzero"),
    (("min-width",), "said"),
    (("min-height",), "said"),
    (("resizable",), "false"),
    (("maximizable",), "false"),
    (("minimizable",), "false"),
    (("remember-frame",), "true"),
    (("restore",), "true"),
    (("copies",), "said"),
    (("listed",), "said"),
)

# `manifest.rs`'s `MOST_EVENT_LIFE_SECONDS`: the most an overlay opened from
# an event may stay up (5 when unsaid).
MOST_EVENT_LIFE_SECONDS = 30


def overlay_refusal(window: dict):
    """The first key an overlay says that it does not have, by its manifest
    spelling, or None — `manifest.rs`'s `overlay_refusal`."""
    for keys, how in OVERLAY_REFUSED:
        for key in keys:
            if key not in window:
                continue
            value = window[key]
            said = {
                "said": True,
                "text": bool(str(value).strip()),
                "nonzero": value != 0,
                "false": value is False,
                "true": value is True,
            }[how]
            if said:
                return keys[0]
    return None


U64_PART_RE = re.compile(r"\+?[0-9]+\Z")


def parse_triplet(text: str):
    """`manifest::parse_triplet`: "major.minor.patch" as three numbers, or
    None. Each part is what Rust's `u64` parse takes — ASCII digits with an
    optional leading `+`, below 2**64 — not what `str.isdigit` takes, which
    is any Unicode digit ("١") and the superscripts ("¹"), the last of which
    `int` then refuses with a traceback."""
    parts = text.split(".")
    if len(parts) != 3 or not all(U64_PART_RE.match(part) for part in parts):
        return None
    numbers = tuple(int(part) for part in parts)
    return numbers if all(number < 2**64 for number in numbers) else None


def version_tuple(text: str) -> tuple:
    """A `min-lumi-version` as numbers to compare — (0, 0, 0) for one that is
    missing or not three numbers, which is below every floor this checks.
    Trimmed as Lumi trims it (`rust_trim`)."""
    return parse_triplet(rust_trim(str(text))) or (0, 0, 0)


def fail(entry_id: str, why: str):
    sys.exit(f"error: {entry_id}: {why}")


def check_params(entry_id: str, owner: str, params: list, settings: bool = False, node: bool = False):
    names = set()
    for param in params:
        name = param.get("name", "")
        if not name.strip():
            fail(entry_id, f"a param of {owner} has no name")
        # Mirrors the installer: only a [[settings]] field may say scope,
        # and byProfile is the key Lumi keeps per-profile values under.
        if settings and name == "byProfile":
            fail(entry_id, "a setting may not be called byProfile: Lumi keeps per-profile values under that name")
        scope = param.get("scope", "")
        if scope not in ("", "mac", "profile"):
            fail(entry_id, f"{owner}'s {name} has scope {scope!r} — mac and profile are the scopes")
        if scope == "profile" and not settings:
            fail(entry_id, f"{owner}'s {name} has a scope, which only a [[settings]] field may have")
        if name in names:
            fail(entry_id, f"{owner} declares {name} twice")
        names.add(name)
        kind = param.get("kind", "")
        if kind not in PARAM_KINDS:
            fail(entry_id, f"{owner}'s {name} has unknown kind {kind!r}")
        # The installer refuses a node's multiselect: the flow editor has no
        # control holding several answers.
        if kind == "multiselect" and node:
            fail(entry_id, f"{owner}'s {name} is a multiselect, which a flow node cannot have yet — use one bool per option")
        options = param.get("options", [])
        if kind in CHOICE_KINDS and not options:
            fail(entry_id, f"{owner}'s {name} is a select with nothing to select")
        if kind == "segmented" and len(options) > 5:
            fail(entry_id, f"{owner}'s {name} is segmented with {len(options)} options — five fit side by side; use a select")
        if "search" in param and kind not in ("select", "multiselect"):
            fail(entry_id, f"{owner}'s {name} has search, which only a select or a multiselect takes")
        values = [option.get("value", "") for option in options]
        for index, value in enumerate(values):
            if value in values[:index]:
                fail(entry_id, f"{owner}'s {name} offers the value {value!r} twice")
        # A multiselect defaults to a list of its options; every other kind
        # to a string. Absent is fine for both.
        default = param.get("default", "")
        if kind == "multiselect":
            if not isinstance(default, list):
                if default != "":
                    fail(entry_id, f'{owner}\'s {name} is a multiselect, so its default is a list: default = ["a", "b"]')
            else:
                stray = next((value for value in default if value not in values), None)
                if stray is not None:
                    fail(entry_id, f"{owner}'s {name} defaults to {stray!r}, which is not one of its options")
        elif isinstance(default, list):
            fail(entry_id, f"{owner}'s {name} has a list for its default, which only a multiselect takes")


def check_manifest(entry_id: str, manifest: dict):
    ext = manifest.get("extension") or fail(entry_id, "no [extension] table")
    mid = ext.get("id", "")
    if mid != entry_id:
        fail(entry_id, f"manifest names itself {mid!r}; the entry and manifest id must match")
    if not ID_RE.match(mid) or mid.startswith("."):
        fail(entry_id, "id may hold only letters, digits, '.', '-', '_' and not start with '.'")
    if not ext.get("name", "").strip():
        fail(entry_id, "the extension has no name")
    if not ext.get("version", "").strip():
        fail(entry_id, "the extension has no version")
    # Three numbers and nothing after them: Lumi's update check reads a
    # version as `major.minor.patch` (`manifest::parse_triplet`) and offers
    # nothing past one it cannot read, so a copy installed at
    # `1.2.0-beta.1` would never hear of 1.2.0. A beta is the entry's
    # `beta = true` in extensions.toml, which needs no special version.
    if not RELEASE_RE.match(ext["version"]):
        fail(
            entry_id,
            f"version {ext['version']!r} is not three numbers like 1.2.0 — Lumi never offers an update "
            "past a pre-release; ask for beta = true in extensions.toml instead",
        )
    # `manifest::parse`'s floor, same sentence: a `min-lumi-version` Lumi cannot
    # read as three numbers refuses the whole manifest, so one only a floor
    # below would have noticed (and then named as too low) is refused here.
    floor = ext.get("min-lumi-version", ext.get("min_lumi_version", ""))
    if not isinstance(floor, str):
        fail(entry_id, f"min-lumi-version = {floor!r} is not text")
    if rust_trim(floor) and parse_triplet(rust_trim(floor)) is None:
        fail(
            entry_id,
            f"min-lumi-version {json.dumps(rust_trim(floor), ensure_ascii=False)} is not a plain major.minor.patch number",
        )
    for word in ext.get("capabilities", []):
        if word not in CAPABILITIES:
            fail(entry_id, f"capability {word!r} is not one the host offers ({sorted(CAPABILITIES)})")
    # `manifest.rs`'s refusal, word for word: an extension that sees every
    # key may hold no word that reaches past the Mac — nor `speech`, whose
    # hints are text sent to a model (Lumi 1.64).
    if "text-input" in ext.get("capabilities", []):
        for reaching in ("network", "ai", "speech"):
            if reaching in ext.get("capabilities", []):
                fail(entry_id, f"text-input cannot be declared with {reaching}: an extension that sees every key you type may not be able to send anything off this Mac")
    # `manifest.rs` again: the microphone and what the Mac plays are heard by
    # `speech`, as words, by `keep-audio`, as a recording kept, or by
    # `audio-levels`, for how loud alone, and by nothing else; how loud
    # stands alone since Lumi 1.73, when it hears what Lumi itself plays with
    # no source word; the voices it remembers are named from words, so
    # speech's alone; and `keep-audio` keeps a source.
    declared = ext.get("capabilities", [])
    hears = any(word in declared for word in ("speech", "keep-audio", "audio-levels"))
    for source in ("microphone", "system-audio"):
        if source in declared and not hears:
            fail(entry_id, f"{source} needs something that hears it: declare speech, keep-audio or audio-levels beside it")
            break
    if "voices" in declared and "speech" not in declared:
        fail(entry_id, "voices are named from what speech hears: declare speech beside it")
    if "keep-audio" in declared and "microphone" not in declared and "system-audio" not in declared:
        fail(entry_id, "keep-audio keeps what the microphone or the system audio hears: declare one of them beside it")
    # `manifest.rs`: the site an app using a microphone shows is asked of an
    # app in the set `microphone-use` tells, and of no other.
    if "microphone-sites" in declared and "microphone-use" not in declared:
        fail(entry_id, "microphone-sites reads the site an app using a microphone shows: declare microphone-use beside it")
    # `manifest.rs`'s `longest-recording-minutes`: where the person's longest
    # recording starts — a whole number of minutes inside the bounds the
    # Permissions sheet holds to (`manifest::RECORDING_MINUTES`), said only
    # beside a source with no end of its own. Refused, not moved, as Lumi
    # refuses it: what a developer wrote is what runs.
    if "longest-recording-minutes" in ext or "longest_recording_minutes" in ext:
        minutes = ext.get("longest-recording-minutes", ext.get("longest_recording_minutes"))
        if "microphone" not in declared and "system-audio" not in declared:
            fail(entry_id, "longest-recording-minutes says how long a recording runs, which needs microphone or system-audio — add one to capabilities")
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 480:
            fail(entry_id, f"longest-recording-minutes is {minutes!r}; it may be 1 to 480 minutes")
    for name in ext.get("events", []):
        if name not in EVENTS:
            fail(entry_id, f"unknown event {name!r} — Lumi sends {sorted(EVENTS)}")
        if EVENTS[name] is not None and EVENTS[name] not in holding(ext):
            fail(entry_id, f"hearing {name!r} needs the {EVENTS[name]} capability — add it to capabilities")
    if "away" in ext.get("events", []) or "away" in declared:
        floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
        if version_tuple(floor) < AWAY_SINCE:
            fail(
                entry_id,
                'the away event and capability are told from Lumi 1.81.0 — an older Lumi refuses the manifest; '
                'set min-lumi-version to "1.81.0" or later',
            )
    calendar_words = {"calendar", "reminders", "calendar-changed", "reminders-changed"}
    if calendar_words & (set(ext.get("events", [])) | set(declared)):
        floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
        if version_tuple(floor) < CALENDAR_SINCE:
            fail(
                entry_id,
                'the calendar and reminders capabilities and events are told from Lumi 1.94.0 — an older Lumi '
                'refuses the manifest; set min-lumi-version to "1.94.0" or later',
            )
    kept_words = {"audio-output-use", "kept-press"}
    if kept_words & (set(ext.get("events", [])) | set(declared)):
        floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
        if version_tuple(floor) < KEPT_PRESS_SINCE:
            fail(
                entry_id,
                'the audio-output-use capability and event and the kept-press event are told from Lumi 1.102.0 — '
                'an older Lumi refuses the manifest; set min-lumi-version to "1.102.0" or later',
            )
    if "interrupted" in ext.get("events", []):
        floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
        if version_tuple(floor) < INTERRUPTED_SINCE:
            fail(
                entry_id,
                'the interrupted event is told from Lumi 1.103.0 — an older Lumi refuses the manifest; '
                'set min-lumi-version to "1.103.0" or later',
            )
    volumes_words = {"volumes", "file-index", "volumes-changed", "scan"}
    if volumes_words & (set(ext.get("events", [])) | set(declared)):
        floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
        if version_tuple(floor) < VOLUMES_SINCE:
            fail(
                entry_id,
                'the volumes and file-index capabilities and the volumes-changed and scan events are told from '
                'Lumi 1.106.0 — an older Lumi refuses the manifest; set min-lumi-version to "1.106.0" or later',
            )
    if "clipboard-ocr" in ext.get("events", []) and "clipboard" not in ext.get("events", []):
        fail(entry_id, 'hearing "clipboard-ocr" needs "clipboard" too — the text names a copy the extension has to have heard')
    # `manifest.rs`'s `switches_of`: where each of Lumi's switches starts, in
    # `[switches]` or by a switch's older `*-default` key.
    check_switches(entry_id, manifest)
    check_suggestions(entry_id, manifest)
    check_focus_areas(entry_id, manifest)
    # And `manifest.rs`'s `launcher_of`: the extension's app in Applications.
    # What its `window` and `tab` name is checked once the windows and tabs
    # are (`check_launcher_targets`, below).
    launcher = check_launcher(entry_id, manifest)
    # And `menu-bar-item-heading`, whether the menu bar item's menu starts
    # with the extension's name — only beside the capability that draws one.
    if "menu-bar-item-heading" in ext or "menu_bar_item_heading" in ext:
        heading = ext.get("menu-bar-item-heading", ext.get("menu_bar_item_heading"))
        if not isinstance(heading, bool):
            fail(entry_id, f"menu-bar-item-heading = {heading!r} is not true or false")
        if "menu-bar-item" not in ext.get("capabilities", []):
            fail(entry_id, "menu-bar-item-heading says whether the menu bar item's menu starts with the extension's name, which needs the menu-bar-item capability — add it to capabilities")
    # And `sound-stop-row`, whether Lumi's menu holds a Stop row while the
    # extension's sounds play (Lumi 1.74) — only beside the word that plays
    # them.
    if "sound-stop-row" in ext or "sound_stop_row" in ext:
        stop_row = ext.get("sound-stop-row", ext.get("sound_stop_row"))
        if not isinstance(stop_row, bool):
            fail(entry_id, f"sound-stop-row = {stop_row!r} is not true or false")
        if "sound" not in ext.get("capabilities", []):
            fail(entry_id, "sound-stop-row says whether Lumi's menu shows a Stop row while the extension's sounds play, which needs the sound capability — add it to capabilities")
    # And `overlay-row`, whether Lumi's menu holds a Hide row while an overlay
    # of the extension is up (Lumi 1.79) — only beside an overlay.
    if "overlay-row" in ext or "overlay_row" in ext:
        overlay_row = ext.get("overlay-row", ext.get("overlay_row"))
        if not isinstance(overlay_row, bool):
            fail(entry_id, f"overlay-row = {overlay_row!r} is not true or false")
        overlays = any(
            (str(window.get("kind", "")).strip() or "window") == "overlay" for window in manifest.get("window", [])
        )
        if not overlays:
            fail(entry_id, "overlay-row says whether Lumi's menu shows a Hide row while an overlay of the extension is up, which needs a window declaring kind = \"overlay\"")
    # And `audio-devices-row`, whether Lumi's menu holds an Unmute row while
    # the extension holds a sound device muted (Lumi 1.77) — only beside the
    # word that holds one.
    if "audio-devices-row" in ext or "audio_devices_row" in ext:
        devices_row = ext.get("audio-devices-row", ext.get("audio_devices_row"))
        if not isinstance(devices_row, bool):
            fail(entry_id, f"audio-devices-row = {devices_row!r} is not true or false")
        if "audio-devices" not in ext.get("capabilities", []):
            fail(entry_id, "audio-devices-row says whether Lumi's menu shows an Unmute row while the extension holds a device muted, which needs the audio-devices capability — add it to capabilities")
    # And `menu-bar-item-settings`, whether that menu ends with Lumi's row
    # onto the extension's settings — the same rule.
    if "menu-bar-item-settings" in ext or "menu_bar_item_settings" in ext:
        settings_row = ext.get("menu-bar-item-settings", ext.get("menu_bar_item_settings"))
        if not isinstance(settings_row, bool):
            fail(entry_id, f"menu-bar-item-settings = {settings_row!r} is not true or false")
        if "menu-bar-item" not in ext.get("capabilities", []):
            fail(entry_id, "menu-bar-item-settings says whether the menu bar item's menu ends with a row onto the extension's settings, which needs the menu-bar-item capability — add it to capabilities")
    # And `menu-bar-item-right-click` (Lumi 1.61): the command a right-click
    # on the item runs instead of opening its menu — one this manifest
    # declares, beside the capability, same sentences.
    if "menu-bar-item-right-click" in ext or "menu_bar_item_right_click" in ext:
        right_click = ext.get("menu-bar-item-right-click", ext.get("menu_bar_item_right_click"))
        if not isinstance(right_click, str):
            fail(entry_id, f"menu-bar-item-right-click = {right_click!r} is not a command's name")
        if "menu-bar-item" not in ext.get("capabilities", []):
            fail(entry_id, "menu-bar-item-right-click names the command a right-click on the menu bar item runs, which needs the menu-bar-item capability — add it to capabilities")
        if right_click.strip() not in {c.get("name", "") for c in manifest.get("command", [])}:
            fail(entry_id, f"menu-bar-item-right-click names the command {right_click.strip()!r}, which this manifest does not declare")
    seen = set()
    for command in manifest.get("command", []):
        name = command.get("name", "")
        if not name.strip():
            fail(entry_id, "a command has no name")
        if name in seen:
            fail(entry_id, f"two commands are named {name}")
        seen.add(name)
        check_params(entry_id, name, command.get("params", []))
        # `hold = true` (Lumi 1.79): a held command, run once when its key
        # goes down and once when it comes up — `ext::manifest::Command::hold`.
        # A Lumi before 1.79 ignores the key and runs it once, on the press,
        # never telling the release: for push-to-talk, a microphone left live.
        # So a manifest that declares one must name 1.79.0 as its floor, and
        # Lumi's own floor check keeps it off an older release.
        held = command.get("hold", False)
        if not isinstance(held, bool):
            fail(entry_id, f"command {name}: hold = {held!r} is not true or false")
        # `held-after-ms` (Lumi 1.79): when a held key is told it is held,
        # once, between its down and its up — `manifest::HELD_AFTER_MS`.
        held_after = command.get("held-after-ms", command.get("held_after_ms"))
        if held_after is not None:
            if not held:
                fail(entry_id, f"command {name}: held-after-ms says when a held key is told it is held, which needs hold = true")
            if isinstance(held_after, bool) or not isinstance(held_after, int) or not 100 <= held_after <= 2000:
                fail(entry_id, f"command {name}: held-after-ms = {held_after!r} is not between 100 and 2000")
        if held:
            if any(param.get("name") == "hold" for param in command.get("params", [])):
                fail(entry_id, f"command {name} is held (hold = true), and a held command's runs carry Lumi's \"hold\" in their params — give the param another name")
            floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
            if version_tuple(floor) < HOLD_SINCE:
                fail(entry_id, f"command {name} is held (hold = true), which Lumi reads from 1.79.0 — an older Lumi runs it once, on the press, and never tells the release; set min-lumi-version to \"1.79.0\" or later")
        suggested = str(command.get("suggested-key", "")).strip()
        if suggested:
            why = suggested_key_problem(suggested)
            if why:
                fail(entry_id, f"command {name}: {why}")
    seen = set()
    for node in manifest.get("node", []):
        name = node.get("name", "")
        if not NAME_RE.match(name):
            fail(entry_id, f"node name {name!r} may hold only letters, digits, '-' and '_'")
        if name in seen:
            fail(entry_id, f"two nodes are named {name}")
        seen.add(name)
        check_params(entry_id, name, node.get("params", []), node=True)
    check_params(entry_id, "settings", manifest.get("settings", []), settings=True)
    seen = set()
    for window in manifest.get("window", []):
        name = window.get("name", "")
        if not NAME_RE.match(name):
            fail(entry_id, f"window name {name!r} may hold only letters, digits, '-' and '_'")
        if name in seen:
            fail(entry_id, f"two windows are named {name}")
        seen.add(name)
        path = window.get("path", "") or "index.html"
        if not is_valid_ui_path(path):
            fail(entry_id, f"window {name} points at {path!r}, which is not a plain relative path")
        # `manifest.rs`'s kind and position rules, same sentences.
        kind = str(window.get("kind", "")).strip() or "window"
        if kind not in ("window", "panel", "overlay"):
            fail(entry_id, f'the window {name} asks for kind {kind!r}; a window is "window", "panel" or "overlay"')
        # `manifest.rs`'s overlay rules (Lumi 1.79), same sentences: every key
        # about where a window stands, what takes the keyboard or the pointer,
        # how it is reshaped or a place it was left is refused beside
        # `kind = "overlay"`, and `display`, `cover` and `event-life-seconds`
        # are an overlay's alone. An older Lumi refuses the kind, so the
        # manifest names 1.79.0 as its floor.
        if kind == "overlay":
            refused = overlay_refusal(window)
            if refused:
                fail(
                    entry_id,
                    f"the overlay {name} sets {refused}, which an overlay does not have — Lumi places it over a whole "
                    "display, and it never takes the pointer or the keyboard",
                )
            display = window.get("display", "")
            if not isinstance(display, str) or display.strip() not in ("", "pointer", "each"):
                fail(entry_id, f'the overlay {name} asks for display {display!r}; an overlay covers "pointer" or "each"')
            cover = window.get("cover", "")
            if not isinstance(cover, str) or cover.strip() not in ("", "display", "below-menu-bar"):
                fail(entry_id, f'the overlay {name} asks for cover {cover!r}; an overlay covers "display" or "below-menu-bar"')
            for key in ("event-life-seconds", "event_life_seconds"):
                if key not in window:
                    continue
                life = window[key]
                if isinstance(life, bool) or not isinstance(life, int) or not 1 <= life <= MOST_EVENT_LIFE_SECONDS:
                    fail(
                        entry_id,
                        f"the overlay {name} asks for an event-life-seconds of {life}; an overlay an event opens "
                        f"stays 1 to {MOST_EVENT_LIFE_SECONDS} seconds",
                    )
            floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
            if version_tuple(floor) < OVERLAY_SINCE:
                fail(
                    entry_id,
                    f'the window {name} is an overlay (kind = "overlay"), which Lumi draws from 1.79.0 — an older Lumi '
                    'refuses the manifest; set min-lumi-version to "1.79.0" or later',
                )
        else:
            for key, spelling in (
                ("display", "display"),
                ("cover", "cover"),
                ("event-life-seconds", "event-life-seconds"),
                ("event_life_seconds", "event-life-seconds"),
            ):
                if key in window:
                    fail(entry_id, f'the window {name} sets {spelling}, which only an overlay (kind = "overlay") has')
        position = str(window.get("position", "")).strip()
        # "cursor" is the default, so saying it on a plain window is allowed.
        if position not in ("", "cursor") and kind == "window":
            fail(entry_id, f"the window {name} sets a position, which only a panel has")
        if position not in PANEL_POSITIONS:
            fail(
                entry_id,
                f'the panel {name} asks for position {position!r}; a panel opens at "cursor", "center", '
                '"top-left", "top-right", "bottom-left", "bottom-right", "selection", "menu-bar-item" or "window"',
            )
        # `manifest.rs`'s rule for a panel under the extension's own item in
        # the menu bar (Lumi 1.61): what a click on that item opens, so it
        # needs the item's capability. One per extension, below the loop.
        under_item = position == "menu-bar-item" and kind == "panel"
        if under_item and "menu-bar-item" not in ext.get("capabilities", []):
            fail(
                entry_id,
                f"the panel {name} opens under the extension's item in the menu bar, which needs the "
                "menu-bar-item capability — add it to capabilities",
            )
        # `manifest.rs`'s anchor rule (Lumi 1.47; side "pointer" 1.48): a
        # panel beside the selection's, under the menu bar item's (Lumi
        # 1.61), or beside another of its windows' (Lumi 1.66), its words or
        # nothing, same sentences. Under the item it is an edge alone: there
        # is no side above the menu bar. Beside a window it names the window,
        # which no other position has, and goes above or below it — or beside
        # it across, to its right or left (Lumi 1.90, a floor of its own).
        beside_window = position == "window" and kind == "panel"
        anchor = window.get("anchor", {}) if beside_window else window.get("anchor")
        if beside_window:
            named = beside_names(anchor)
            if not named:
                fail(entry_id, f'the panel {name} opens beside another window and names none; add anchor = {{ window = "…" }}')
            # Several (Lumi 1.93): beside whichever of them asked — each
            # named, none twice, same sentences; an older Lumi refuses the
            # list, so it names its floor.
            if "" in named:
                fail(entry_id, f"the panel {name} lists a window with no name in anchor window")
            twice = next((one for k, one in enumerate(named) if one in named[:k]), None)
            if twice is not None:
                fail(entry_id, f"the panel {name} names {twice!r} twice in anchor window")
            if isinstance(anchor.get("window"), list):
                floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
                if version_tuple(floor) < BESIDE_SEVERAL_SINCE:
                    fail(
                        entry_id,
                        f"the panel {name} stands beside whichever of several windows asked (anchor window a list), "
                        'which Lumi reads from 1.93.0 — an older Lumi refuses the manifest; set min-lumi-version to "1.93.0" or later',
                    )
        elif beside_names(anchor):
            fail(entry_id, f'the window {name} sets anchor window, which only a panel at position = "window" has')
        # Going where its window goes (Lumi 1.69): that position's alone too,
        # a yes or a no — an older Lumi refuses the key, so a manifest saying
        # it raises its floor.
        if isinstance(anchor, dict) and "follow" in anchor:
            if not beside_window:
                fail(entry_id, f'the window {name} sets anchor follow, which only a panel at position = "window" has')
            if not isinstance(anchor["follow"], bool):
                fail(entry_id, f"the panel {name}'s anchor follow is true or false")
        if "anchor" in window:
            if position not in ("selection", "menu-bar-item", "window") or kind != "panel":
                fail(
                    entry_id,
                    f'the window {name} sets an anchor, which only a panel at position = "selection", '
                    '"menu-bar-item" or "window" has',
                )
            if not isinstance(anchor, dict) or not set(anchor) <= {"at", "side", "window", "follow"}:
                fail(entry_id, f"the panel {name}'s anchor is a table of at and side")
            at = str(anchor.get("at", "")).strip()
            side = str(anchor.get("side", "")).strip()
            if beside_window:
                if at not in ("", "start", "end", "center", "pointer"):
                    fail(entry_id, f'the panel {name} asks for anchor at {at!r}; a panel beside a window stands at "start", "end", "center" or "pointer"')
                if side not in ("", "above", "below", "trailing", "leading"):
                    fail(entry_id, f'the panel {name} asks for anchor side {side!r}; a panel beside a window goes "above", "below", "trailing" or "leading"')
                if side in ("trailing", "leading"):
                    floor = ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
                    if version_tuple(floor) < ACROSS_SINCE:
                        fail(
                            entry_id,
                            f'the panel {name} stands beside its window across (anchor side {side!r}), which Lumi '
                            'places from 1.90.0 — an older Lumi refuses the manifest; set min-lumi-version to "1.90.0" or later',
                        )
            if under_item:
                if side:
                    fail(
                        entry_id,
                        f"the panel {name} opens under the extension's item in the menu bar and sets anchor side; "
                        "it always goes below the item",
                    )
                if at not in ("", "start", "end", "center", "pointer"):
                    fail(entry_id, f'the panel {name} asks for anchor at {at!r}; a panel under the menu bar item stands at "start", "end", "center" or "pointer"')
            if at not in ("", "start", "end", "center", "pointer"):
                fail(entry_id, f'the panel {name} asks for anchor at {at!r}; a panel beside the selection stands at "start", "end", "center" or "pointer"')
            if not beside_window and side not in ("", "above", "below", "pointer"):
                fail(entry_id, f'the panel {name} asks for anchor side {side!r}; a panel beside the selection goes "above", "below" or "pointer"')
        # `manifest.rs`'s scroll rule (Lumi 1.53): a panel beside the
        # selection's alone, "hide" or "follow", same sentences. An older
        # Lumi ignores the key.
        if "scroll" in window:
            if position != "selection" or kind != "panel":
                fail(entry_id, f'the window {name} sets scroll, which only a panel at position = "selection" has')
            scroll = str(window["scroll"]).strip()
            if scroll not in ("hide", "follow"):
                fail(entry_id, f'the panel {name} asks for scroll = {scroll!r}; a panel beside the selection does "hide" or "follow" when its text is scrolled')
        # `manifest.rs`'s rule for a panel beside the selection (Lumi 1.47),
        # and under the menu bar item (Lumi 1.61): it has no place of its
        # own, so no key about one, same sentence.
        if position in ("selection", "menu-bar-item", "window") and kind == "panel":
            opens, placed_by = {
                "selection": ("beside the selection", "the selection"),
                "window": ("beside another of the extension's windows", "that window"),
            }.get(position, ("under the extension's item in the menu bar", "that item"))
            for key in ("remember-frame", "restore", "copies"):
                if key in window and window[key] not in (False, None):
                    fail(
                        entry_id,
                        f"the panel {name} opens {opens} and sets {key}; a panel placed by "
                        f"{placed_by} has no place of its own to remember, bring back or step copies from",
                    )
                    break
        # `manifest.rs`'s focus rule: a panel's alone, and a boolean.
        if "focus" in window:
            if kind == "window":
                fail(entry_id, f"the window {name} sets focus, which only a panel has — a window always takes the keyboard")
            if not isinstance(window["focus"], bool):
                fail(entry_id, f"the panel {name}'s focus = {window['focus']!r} is not true or false")
        # `manifest.rs`'s capturable rule: a window's or an overlay's (Lumi
        # 1.79: kept out of other apps' captures), and a boolean.
        if "capturable" in window:
            if kind == "panel":
                fail(entry_id, f"the panel {name} sets capturable, which only a window has — Lumi's captures leave every panel out already")
            if not isinstance(window["capturable"], bool):
                fail(entry_id, f"the window {name}'s capturable = {window['capturable']!r} is not true or false")
        # `manifest.rs`'s app-name rule (Lumi 1.65), same sentences: a
        # window's alone — a panel never brings Lumi's menu bar forward — and
        # held to `app_name_refusal` once trimmed, the rule the extension's
        # app in Applications is held to too (one line of 1 to 32 characters,
        # and since Lumi 1.89 no mix of scripts that makes a lookalike). An
        # older Lumi ignores the key, and its menu bar reads Lumi there; one
        # before 1.89 accepts any mix, so the stricter rule needs no floor.
        if "app-name" in window:
            app_name = window["app-name"]
            if kind == "panel":
                fail(entry_id, f"the panel {name} sets app-name, which only a window has: a panel never brings Lumi's menu bar forward")
            elif not isinstance(app_name, str):
                fail(entry_id, f"the window {name}'s app-name = {app_name!r} is not text")
            else:
                problem = app_name_refusal(rust_trim(app_name))
                if problem:
                    fail(entry_id, f"the window {name}'s app-name {problem}")
        # `manifest.rs`'s window-buttons rule (Lumi 1.88), same sentences: a
        # window's alone — a panel or an overlay has no title bar buttons —
        # and "all" or "close". No floor: an older Lumi ignores the key and
        # draws all three buttons, greyed where the manifest also says
        # maximizable and minimizable false, which is the fallback the docs
        # ask an author to write beside it.
        if "window-buttons" in window:
            buttons = window["window-buttons"]
            if kind != "window":
                fail(entry_id, f"the {kind} {name} sets window-buttons, which only a window has: a panel or an overlay has no title bar buttons")
            elif not isinstance(buttons, str) or buttons.strip() not in ("all", "close"):
                fail(entry_id, f'the window {name}\'s window-buttons = "{buttons}" is not "all" or "close"')
        # `manifest.rs`'s all-desktops rule (Lumi 1.65), same sentences: a
        # panel's that stands on its own — not a window's, which has the
        # desktop macOS gives it, and not one beside the selection or under
        # its menu bar item, which goes when the person moves on — and a
        # boolean. An older Lumi ignores the key, and the panel stays on the
        # desktop it opened on.
        for key in ("all-desktops", "all_desktops"):
            if key not in window:
                continue
            if kind != "panel":
                fail(entry_id, f"the window {name} sets all-desktops, which only a panel has — a window has the desktop macOS gives it")
            elif position in ("selection", "menu-bar-item"):
                fail(
                    entry_id,
                    f"the window {name} sets all-desktops, which a panel beside the selection or under its "
                    "menu bar item does not have — it goes when the person moves on",
                )
            elif not isinstance(window[key], bool):
                fail(entry_id, f"the panel {name}'s all-desktops = {window[key]!r} is not true or false")
        # `manifest.rs`'s remember-frame rule: every kind's, and a boolean —
        # Lumi refuses anything else as a manifest that does not parse.
        if "remember-frame" in window and not isinstance(window["remember-frame"], bool):
            fail(entry_id, f"the window {name}'s remember-frame = {window['remember-frame']!r} is not true or false")
        # `manifest.rs`'s material rule, same sentences.
        material = str(window.get("material", "")).strip()
        if material and kind == "window":
            fail(entry_id, f"the window {name} sets a material, which only a panel has")
        if material not in ("", "popover", "hud", "sidebar", "clear"):
            fail(entry_id, f'the panel {name} asks for material {material!r}; a panel\'s material is "popover", "hud", "sidebar" or "clear"')
        # `manifest.rs`'s listed rule: every kind's, and a boolean.
        if "listed" in window and not isinstance(window["listed"], bool):
            fail(entry_id, f"the window {name}'s listed = {window['listed']!r} is not true or false")
        # `manifest.rs`'s keep-alive and preload rules, same sentences: a
        # window's or a panel's (a window's since Lumi 1.65), one page per
        # declaration, and loaded ahead only when kept (Lumi 1.45).
        what = kind
        if "keep-alive" in window:
            if not isinstance(window["keep-alive"], bool):
                fail(entry_id, f"the {what} {name}'s keep-alive = {window['keep-alive']!r} is not true or false")
            if window["keep-alive"] is True and "copies" in window:
                fail(entry_id, f"the {what} {name} has copies and says keep-alive = true; a kept page is one {what}'s — leave copies out")
        if "preload" in window:
            if not isinstance(window["preload"], bool):
                fail(entry_id, f"the {what} {name}'s preload = {window['preload']!r} is not true or false")
            if window["preload"] is True and window.get("keep-alive") is not True:
                fail(entry_id, f"the {what} {name} asks to be loaded ahead, which needs keep-alive = true — a page loaded ahead is a page kept")
            if window["preload"] is True and "preload" not in ext.get("capabilities", []):
                fail(entry_id, f"the {what} {name} asks to be loaded ahead, which needs the preload capability — add it to capabilities")
        # `manifest.rs`'s keep-sites rule (Lumi 1.65), same sentence: a kept
        # page's alone, and true or false. An older Lumi ignores the key and
        # blanks the sites as before.
        for key in ("keep-sites", "keep_sites"):
            if key not in window:
                continue
            if not isinstance(window[key], bool):
                fail(entry_id, f"the {what} {name}'s keep-sites = {window[key]!r} is not true or false")
            elif window[key] is True and window.get("keep-alive") is not True:
                fail(entry_id, f"the {what} {name} asks to keep its sites while it is put away, which needs keep-alive = true — only a kept page has sites left to keep")
        # `manifest.rs`'s copies rule, same sentences: 2 to 32, never listed.
        if "copies" in window:
            copies = window["copies"]
            if isinstance(copies, bool) or not isinstance(copies, int) or not 2 <= copies <= MAX_COPIES:
                fail(entry_id, f"the window {name} asks for {copies!r} copies; a window has 2 to {MAX_COPIES}, or leaves copies out to be one")
            if window.get("listed") is True:
                fail(entry_id, f"the window {name} has copies and says listed = true; a copy has no button — only the extension knows what one is for")
        # `manifest.rs`'s overhang rule, same sentences: a panel's with a
        # material, a distance in points for every side or a table of the
        # sides that have one (Lumi 1.41). Lumi clamps a long one to 400.
        if "overhang" in window:
            overhang = window["overhang"]
            if kind == "window":
                fail(entry_id, f"the window {name} sets an overhang, which only a panel has — a window's page draws inside its frame")
            if not material:
                fail(entry_id, f"the panel {name} sets an overhang, which needs a material: the band around the panel is see-through, and a panel without one is an opaque sheet")
            sides = overhang if isinstance(overhang, dict) else {"": overhang}
            if isinstance(overhang, dict) and not set(overhang) <= {"above", "below", "left", "right"}:
                fail(entry_id, f"the panel {name}'s overhang is a distance in points, or a table of sides: above, below, left, right")
            for side, points in sides.items():
                if isinstance(points, bool) or not isinstance(points, (int, float)) or not points >= 0:
                    fail(entry_id, f"the panel {name}'s overhang{' ' + side if side else ''} is not a distance in points")
        # `manifest.rs`'s arrow rule (Lumi 1.61; beside a window 1.67), same
        # sentences: a panel's under the menu bar item or beside another
        # window, cut into its glass, and never beside an overhang, whose
        # band it would share.
        if "arrow" in window:
            arrow = window["arrow"]
            if not isinstance(arrow, bool):
                fail(entry_id, f"the window {name}'s arrow = {arrow!r} is not true or false")
            if arrow and (kind != "panel" or position not in ("menu-bar-item", "window")):
                fail(entry_id, f'the window {name} sets arrow, which only a panel at position = "menu-bar-item" or "window" has')
            if arrow and material in ("", "clear"):
                fail(entry_id, f'the panel {name} points an arrow, which is cut into its glass — give it a material other than "clear"')
            if arrow and "overhang" in window:
                fail(entry_id, f"the panel {name} sets arrow and overhang; the arrow stands in a band beside the panel, so leave overhang out")
            # Its band is above and below the panel (Lumi 1.90): an arrow
            # points up or down, never across.
            asked = window.get("anchor")
            across = str(asked.get("side", "")).strip() if isinstance(asked, dict) else ""
            if arrow and across in ("trailing", "leading"):
                fail(
                    entry_id,
                    f'the panel {name} sets arrow and stands beside its window across (anchor side "{across}"); '
                    "an arrow points up or down at what a panel stands below or above, so leave arrow out",
                )
        # `manifest.rs`'s title bar rule, same sentences.
        titlebar = str(window.get("titlebar", "")).strip()
        if titlebar == "unified" and kind == "panel":
            fail(entry_id, f"the panel {name} asks for a unified title bar; a panel has no title bar to unify")
        if titlebar not in ("", "standard", "unified"):
            fail(entry_id, f'the window {name} asks for titlebar {titlebar!r}; a title bar is "standard" or "unified"')
        if "titlebar-height" in window and titlebar != "unified":
            fail(entry_id, f"the window {name} sets a titlebar-height, which only a unified title bar has")
        # `manifest.rs`'s min_size rule: a floor clamped as the size is, and
        # never above the size the window opens at, same sentences.
        # A panel's floor is lower than a window's (`PANEL_*_MIN`, Lumi 1.47).
        floors = (120.0, 32.0) if kind == "panel" else (240.0, 180.0)
        for side, default, least, most in (("width", 480.0, floors[0], 1600.0), ("height", 360.0, floors[1], 1200.0)):
            key = f"min-{side}"
            if key not in window:
                continue
            asked = window[key]
            if isinstance(asked, bool) or not isinstance(asked, (int, float)) or not math.isfinite(asked) or asked <= 0:
                fail(entry_id, f"the window {name}'s {key} is not a size in points")
            raw = window.get(side, 0)
            size = default if not isinstance(raw, (int, float)) or isinstance(raw, bool) or not math.isfinite(raw) or raw <= 0 else min(max(raw, least), most)
            floor = min(max(asked, least), most)
            if floor > size:
                fail(entry_id, f"the window {name}'s {key} ({floor:g}) is more than its {side} ({size:g}); it would open smaller than it may be made")
    # `manifest.rs`'s rule that every name a window answers to is one
    # window's: a copy `card-2` and a window declared `card-2` would be one
    # address for two windows.
    answering = set()
    for window in manifest.get("window", []):
        name = window.get("name", "")
        copies = window.get("copies")
        names = [f"{name}-{k}" for k in range(1, copies + 1)] if "copies" in window else [name]
        for one in names:
            if one in answering:
                fail(entry_id, f"two windows answer to {one}")
            answering.add(one)
    # `manifest.rs`'s rule for a panel beside another of its windows (Lumi
    # 1.66): the window it names is one the manifest declares, and not
    # itself, same sentences. A window declared with `copies` is named by
    # its declaration's name too, which no copy answers to (Lumi 1.76).
    copied = {
        str(window.get("name", ""))
        for window in manifest.get("window", [])
        if "copies" in window
    }
    for window in manifest.get("window", []):
        if str(window.get("position", "")).strip() != "window":
            continue
        if (str(window.get("kind", "")).strip() or "window") != "panel":
            continue
        own = window.get("name", "")
        copies = window.get("copies")
        own_names = [f"{own}-{k}" for k in range(1, copies + 1)] if isinstance(copies, int) else [own]
        # Each window it names, one or several (Lumi 1.93).
        for beside in beside_names(window.get("anchor") or {}):
            if beside in own_names:
                fail(entry_id, f"the panel {own} stands beside itself; anchor window names another window")
            if beside not in answering and beside not in copied:
                fail(entry_id, f"the panel {own} stands beside {beside!r}, which the manifest declares no window as")
    # `manifest.rs`'s rule that one item opens one panel (Lumi 1.61): a
    # second would leave which one a click opens to the order they are listed
    # in, same sentence.
    under_item = [
        window.get("name", "")
        for window in manifest.get("window", [])
        if str(window.get("position", "")).strip() == "menu-bar-item"
        and (str(window.get("kind", "")).strip() or "window") == "panel"
    ]
    if len(under_item) > 1:
        fail(
            entry_id,
            f"the panels {under_item[0]} and {under_item[1]} both open under the extension's item in the "
            "menu bar; a click on it opens one",
        )
    check_page_tabs(entry_id, manifest)
    check_sheets(entry_id, manifest)
    check_shortcuts(entry_id, manifest)
    tabs = check_tabs(entry_id, manifest)
    # `manifest.rs`'s `launcher_targets`, asked once the manifest is whole.
    check_launcher_targets(entry_id, manifest, launcher, tabs)
    check_folders(entry_id, manifest)
    check_agents(entry_id, manifest)
    for noun, path in declared_pages(entry_id, manifest):
        if not is_valid_ui_path(path):
            fail(entry_id, f"the {noun} points at {path!r}, which is not a plain relative path")
    install = manifest.get("install")
    if install is not None and not str(install.get("page", "")).strip():
        # Lumi refuses an [install] table with no page rather than
        # ignoring it: somebody wrote the table meaning it to do something.
        fail(entry_id, "the [install] table names no page")
    for command in manifest.get("command", []):
        icon = str(command.get("icon", "")).strip()
        if icon.endswith(".svg"):
            if not is_valid_ui_path(icon):
                fail(entry_id, f"the command {command.get('name')}'s icon points at {icon!r}, which is not a plain relative path")
        elif icon and not LUCIDE_RE.match(icon):
            fail(
                entry_id,
                f"the command {command.get('name')}'s icon {icon!r} is neither a Lucide icon "
                "name (lowercase words joined by '-') nor an .svg file under ui/",
            )
    return ext


COMPACT_THINKING = ("off", "thread", "low", "medium", "high")

# `manifest.rs`'s agent limits, by the same names.
MAX_AGENTS = 4
MAX_AGENT_NAME = 32
MAX_AGENT_LABEL = 40
MAX_AGENT_DESCRIPTION = 200
MAX_AGENT_LIBRARIES = 8
MOST_AGENT_TOKENS = 32_768
AGENT_THINKING = ("off", "low", "medium", "high")
AGENT_READING = ("fit", "whole")
AGENT_GROUNDING = ("sources", "sources-and-knowledge")
# Names Lumi keeps for libraries it has not built: an agent naming one is
# refused, as `RESERVED_LIBRARIES` is.
RESERVED_LIBRARIES = ("mine",)
AGENT_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
LIBRARY_RE = re.compile(r"^[a-z0-9_-]+$")
# The first Lumi whose world has the agent interface: a component importing
# it does not load on an older one.
AGENT_SINCE = (1, 98, 0)

# `[[agent.slash-command]]`, Lumi 1.100.0's (`manifest::slash_commands_of`,
# `agent::slash`): its limits by the same names, Lumi's own command names,
# and the floor — an older Lumi passes over the key, and its agent answers
# to none of them.
SLASH_SINCE = (1, 100, 0)
MAX_SLASH_COMMANDS = 32
MAX_SLASH_NAME = 32
MAX_SLASH_DESCRIPTION = 100
MAX_SLASH_HINT = 40
BUILT_IN_SLASH = ("clear", "compact", "retry", "title", "think")
SLASH_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
SLASH_TAKES = ("none", "optional", "required")


def check_agents(entry_id: str, manifest: dict):
    """`[[agent]]`, held to Lumi's `manifest::agents_of` in its order and with
    its sentences — the `ai` capability, at most `MAX_AGENTS`, a name of
    letters, digits, '-' and '_', no name twice, no `tools`, a label, a
    one-line description, the instructions a plain path into ui/, the
    thinking, max-tokens, reading and grounding words, the libraries' names
    — and `compact-thinking`, said one way. Plus the floor Lumi cannot ask
    of itself: a component that imports the agent loads from Lumi 1.98.0."""
    agents = manifest.get("agent", [])
    if not agents:
        return
    ext = manifest.get("extension") or {}
    if "ai" not in ext.get("capabilities", []):
        fail(entry_id, "an [[agent]] answers with the AI the person set up in Lumi, so it needs the ai capability")
    if len(agents) > MAX_AGENTS:
        fail(entry_id, f"the manifest declares {len(agents)} agents; at most {MAX_AGENTS}")
    if lumi_floor(ext) < AGENT_SINCE:
        fail(entry_id, "an [[agent]] answers from Lumi 1.98.0, whose world has the agent interface — set min-lumi-version to 1.98.0 or later")
    seen = []
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        name = str(agent.get("name", ""))
        if not name or len(name) > MAX_AGENT_NAME or not AGENT_NAME_RE.match(name):
            fail(entry_id, f"the agent name may hold only letters, digits, '-' and '_', up to {MAX_AGENT_NAME} of them: {json.dumps(name)}")
        if name in seen:
            fail(entry_id, f"two agents are named {name}")
        seen.append(name)
        if "tools" in agent:
            fail(entry_id, f"the agent {name} declares tools, which this version of Lumi does not run")
        label = rust_trim(str(agent.get("label", "")))
        if not label:
            fail(entry_id, f'the agent {name} has no label — say what the person calls it, such as "Meeting Assistant"')
        if len(label) > MAX_AGENT_LABEL or any(ch < " " for ch in label):
            fail(entry_id, f"the agent {name}'s label is one line of at most {MAX_AGENT_LABEL} characters")
        description = rust_trim(str(agent.get("description", "")))
        if len(description) > MAX_AGENT_DESCRIPTION or any(ch < " " for ch in description):
            fail(entry_id, f"the agent {name}'s description is one line of at most {MAX_AGENT_DESCRIPTION} characters")
        instructions = rust_trim(str(agent.get("instructions", "")))
        if instructions and not is_valid_ui_path(instructions):
            fail(entry_id, f"the agent {name}'s instructions are at {json.dumps(instructions)}, which is not a plain relative path into ui/")
        thinking = rust_trim(str(agent.get("thinking", "")))
        if thinking and thinking not in AGENT_THINKING:
            fail(entry_id, f"the agent {name} thinks {json.dumps(thinking)}; an agent's thinking is off, low, medium or high")
        spellings = [key for key in ("compact-thinking", "compact_thinking") if key in agent]
        if len(spellings) > 1:
            fail(entry_id, f"the agent {name} says compact-thinking twice, once as compact_thinking — keep compact-thinking")
        if spellings:
            word = agent[spellings[0]]
            if not isinstance(word, str) or word.strip() not in COMPACT_THINKING + ("",):
                fail(
                    entry_id,
                    f'the agent {name} compacts thinking "{word}"; compact-thinking is off, thread, low, medium or high',
                )
        tokens = agent.get("max-tokens", agent.get("max_tokens", 2_048))
        if not isinstance(tokens, int) or isinstance(tokens, bool) or not 16 <= tokens <= MOST_AGENT_TOKENS:
            fail(entry_id, f"the agent {name}'s max-tokens is {tokens}; it is 16 to {MOST_AGENT_TOKENS}")
        reading = rust_trim(str(agent.get("reading", "")))
        if reading and reading not in AGENT_READING:
            fail(entry_id, f"the agent {name} reads {json.dumps(reading)}; an agent's reading is fit or whole")
        grounding = rust_trim(str(agent.get("grounding", "")))
        if grounding and grounding not in AGENT_GROUNDING:
            fail(entry_id, f"the agent {name}'s grounding is {json.dumps(grounding)}; it is sources or sources-and-knowledge")
        libraries = agent.get("libraries")
        if libraries is not None:
            kept = []
            for library in libraries:
                library = rust_trim(str(library))
                if not library or len(library) > 64 or not LIBRARY_RE.match(library):
                    fail(entry_id, f"the agent {name} reads a library named {json.dumps(library)}; a library's name holds only lowercase letters, digits, '-' and '_', up to 64 of them")
                if library in RESERVED_LIBRARIES:
                    fail(entry_id, f"the agent {name} reads the library {library}, which this version of Lumi does not have")
                if library in kept:
                    fail(entry_id, f"the agent {name} names the library {library} twice")
                kept.append(library)
            if len(kept) > MAX_AGENT_LIBRARIES:
                fail(entry_id, f"the agent {name} reads {len(kept)} libraries; at most {MAX_AGENT_LIBRARIES}")
        check_slash_commands(entry_id, ext, name, agent)


def check_slash_commands(entry_id: str, ext: dict, agent: str, raw: dict):
    """An agent's `[[agent.slash-command]]`s, held to Lumi's
    `manifest::slash_commands_of` in its order and with its sentences: at
    most `MAX_SLASH_COMMANDS`, a name of its own that is none of Lumi's, a
    one-line description, an argument hint of one line, `arguments` agreeing
    with the hint, and a prompt file or `handled = true`, never both nor
    neither. Plus the floor: from Lumi 1.100.0."""
    commands = raw.get("slash-command", raw.get("slash_command"))
    if commands is None:
        return
    if lumi_floor(ext) < SLASH_SINCE:
        fail(entry_id, f"the agent {agent}'s slash commands are read from Lumi 1.100.0 — an older Lumi passes over them; set min-lumi-version to 1.100.0 or later")
    if len(commands) > MAX_SLASH_COMMANDS:
        fail(entry_id, f"the agent {agent} declares {len(commands)} slash commands; at most {MAX_SLASH_COMMANDS}")
    kept = []
    for command in commands:
        if not isinstance(command, dict):
            continue
        name = rust_trim(str(command.get("name", "")))
        if not SLASH_NAME_RE.match(name) or len(name) > MAX_SLASH_NAME:
            fail(
                entry_id,
                f"the agent {agent} has a slash command named {json.dumps(name)}; a name begins with a lowercase letter and holds only lowercase letters, digits and '-', up to {MAX_SLASH_NAME} of them",
            )
        if name in BUILT_IN_SLASH:
            fail(entry_id, f"the agent {agent}'s slash command /{name} is one of Lumi's own; name it something else")
        if name in kept:
            fail(entry_id, f"the agent {agent} has two slash commands named /{name}")
        kept.append(name)
        description = rust_trim(str(command.get("description", "")))
        if not description:
            fail(entry_id, f"the slash command /{name} of the agent {agent} has no description — say in one line what it does, for the / menu")
        if len(description) > MAX_SLASH_DESCRIPTION or any(ch < " " for ch in description):
            fail(entry_id, f"the slash command /{name}'s description is one line of at most {MAX_SLASH_DESCRIPTION} characters")
        hint = rust_trim(str(command.get("argument-hint", command.get("argument_hint", ""))))
        if len(hint) > MAX_SLASH_HINT or any(ch < " " for ch in hint):
            fail(entry_id, f"the slash command /{name}'s argument-hint is one line of at most {MAX_SLASH_HINT} characters")
        takes = rust_trim(str(command.get("arguments", "")))
        if takes and takes not in SLASH_TAKES:
            fail(entry_id, f"the slash command /{name}'s arguments are {json.dumps(takes)}; they are none, optional or required")
        if takes == "required" and not hint:
            fail(entry_id, f"the slash command /{name} requires arguments, so it needs an argument-hint saying what they are")
        if takes == "none" and hint:
            fail(entry_id, f"the slash command /{name} takes no arguments, so it has no argument-hint")
        prompt = rust_trim(str(command.get("prompt", "")))
        handled = command.get("handled", False) is True
        if prompt and handled:
            fail(entry_id, f"the slash command /{name} has a prompt and handled = true; it is one or the other")
        if prompt and not is_valid_ui_path(prompt):
            fail(entry_id, f"the slash command /{name}'s prompt is at {json.dumps(prompt)}, which is not a plain relative path into ui/")
        if not prompt and not handled:
            fail(entry_id, f"the slash command /{name} needs a prompt file, or handled = true for one your extension carries out")


def lumi_floor(ext: dict) -> tuple:
    """The manifest's `min-lumi-version` (or `min_lumi_version`), as numbers."""
    return version_tuple(ext.get("min-lumi-version") or ext.get("min_lumi_version") or "")


def check_switches(entry_id: str, manifest: dict):
    """`[switches]`, with the older `*-default` keys read into it, held to
    Lumi's `manifest::switches_of` in its order and with its sentences: every
    value true or false (serde's, before anything else is asked), every word
    a switch's, no switch said both ways, and none said without its
    capability, whichever spelling said it. One table, as in Lumi: a switch
    Lumi adds is a line in SWITCHES and nothing here."""
    ext = manifest["extension"]
    table = manifest.get("switches", {})
    if not isinstance(table, dict):
        fail(entry_id, "[switches] is a table of where each switch starts: [switches] preload = false")
    for word in sorted(table):
        if not isinstance(table[word], bool):
            fail(entry_id, f"[switches] {word} = {table[word]!r} is not true or false")
    aliases = {}
    for word, _, alias in SWITCHES:
        if alias is None:
            continue
        spellings = [key for key in (alias, alias.replace("-", "_")) if key in ext]
        if len(spellings) > 1:
            fail(entry_id, f"{alias} is said twice, once as {spellings[1]} — keep {alias}")
        if spellings:
            start = ext[spellings[0]]
            if not isinstance(start, bool):
                fail(entry_id, f"{alias} = {start!r} is not true or false")
            aliases[word] = alias
    known = [word for word, _, _ in SWITCHES]
    said = {}
    for word in sorted(table):
        if word not in known:
            fail(entry_id, f"[switches] names {word}, which is no switch Lumi keeps — the switches are {', '.join(known)}")
        said[word] = f"[switches] {word}"
    for word, alias in aliases.items():
        if word in said:
            fail(entry_id, f"{alias} and [switches] {word} both say where the {word} switch starts — keep the [switches] one")
        said[word] = alias
    for word, capability, _ in SWITCHES:
        if word in said and capability not in ext.get("capabilities", []):
            fail(
                entry_id,
                f"{said[word]} says where the {word} switch starts, which needs the {capability} capability — "
                "add it to capabilities",
            )
    if table and lumi_floor(ext) < LAUNCHER_SINCE:
        fail(
            entry_id,
            "[switches] is read from Lumi 1.89.0 — an older Lumi passes over the table, and every switch it "
            'names starts where that Lumi starts it; set min-lumi-version to "1.89.0" or later',
        )


def is_mark(text) -> bool:
    """One mark or symbol, as Lumi's `suggestions::word::is_trigger` has it."""
    one = isinstance(text, str) and len(text) == 1
    return one and not text.isalnum() and text != "_" and unicodedata.category(text)[0] not in "MCZ"


def check_suggestions(entry_id: str, manifest: dict):
    """`[suggestions]`, held to Lumi's `manifest::suggestions_of`: the table and
    the capability need each other and the `suggest` event, and each trigger is
    one mark. Plus the floor: from Lumi 1.121.0."""
    ext = manifest["extension"]
    raw = manifest.get("suggestions")
    if "suggestions" not in ext.get("capabilities", []):
        if raw is not None:
            fail(entry_id, "[suggestions] needs the suggestions capability — add it to capabilities")
        return
    if not isinstance(raw, dict):
        fail(entry_id, "suggestions shows rows after a character of yours — add [suggestions] with triggers")
    triggers = raw.get("triggers")
    if not isinstance(triggers, list) or not 1 <= len(triggers) <= 12:
        fail(entry_id, "[suggestions] triggers lists 1 to 12 characters a word may follow, the first by default")
    for at, trigger in enumerate(triggers):
        if not is_mark(trigger):
            fail(entry_id, f"[suggestions] trigger {trigger!r} must be one mark or symbol: letters, digits, \"_\" and spaces are the word")
        if trigger in triggers[:at]:
            fail(entry_id, f"[suggestions] lists the trigger {trigger!r} twice")
    marks = raw.get("marks", [])
    if marks != "any":
        if not isinstance(marks, list) or len(marks) > 32:
            fail(entry_id, '[suggestions] marks is "any", or a list of at most 32 marks a word may hold')
        for at, mark in enumerate(marks):
            if not is_mark(mark):
                fail(entry_id, f"[suggestions] mark {mark!r} must be one mark or symbol: a word holds letters, digits and \"_\" already")
            if mark in marks[:at]:
                fail(entry_id, f"[suggestions] lists the mark {mark!r} twice")
    if raw.get("layout", "list") not in ("list", "row"):
        fail(entry_id, f"[suggestions] layout {raw['layout']!r} is not one Lumi draws; use \"list\" or \"row\"")
    if "suggest" not in ext.get("events", []):
        fail(entry_id, 'suggestions are asked for with the "suggest" event — add it to events')
    if (parse_triplet(rust_trim(ext.get("min-lumi-version", ext.get("min_lumi_version", "")))) or (0, 0, 0)) < (1, 121, 0):
        fail(entry_id, 'suggestions are drawn from Lumi 1.121.0 — an older Lumi refuses the manifest; set min-lumi-version to "1.121.0" or later')


def check_focus_areas(entry_id: str, manifest: dict):
    """`[[focus-area]]`, held to Lumi's `focus_area::declared`: the tables and
    the event need each other, each place has a name and something to tell it
    by, and text on screen only in apps it names. Plus the floor: from Lumi
    1.122.0."""
    ext = manifest["extension"]
    areas = manifest.get("focus-area", manifest.get("focus_area", []))
    heard = "focus-area" in ext.get("events", [])
    if not isinstance(areas, list) or not all(isinstance(area, dict) for area in areas):
        fail(entry_id, "focus-area is a list of tables — write [[focus-area]]")
    if areas and not heard:
        fail(entry_id, '[[focus-area]] is told with the "focus-area" event — add it to events')
    if heard and not areas:
        fail(entry_id, '"focus-area" tells which of your places the keyboard is in — add a [[focus-area]] for each')
    if len(areas) > 16:
        fail(entry_id, f"there are {len(areas)} [[focus-area]] tables; at most 16")
    names = set()
    for area in areas:
        name = area.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9-]{1,128}", name):
            fail(entry_id, f'[[focus-area]] name {name!r} must be lowercase letters, digits and "-"')
        if name in names:
            fail(entry_id, f"two [[focus-area]] tables are named {name!r}")
        names.add(name)
        rules = area.get("match")
        if not isinstance(rules, list) or not 1 <= len(rules) <= 16 or not all(isinstance(rule, dict) for rule in rules):
            fail(entry_id, f"[[focus-area]] {name!r} needs 1 to 16 [[focus-area.match]] to tell it by")
        for rule in rules:
            said = [key for key in ("id", "class", "role", "heading") if key in rule]
            if len(said) != 1:
                fail(entry_id, f"a match of [[focus-area]] {name!r} needs exactly one of id, class, role and heading")
            value = rule[said[0]]
            if not isinstance(value, str) or not rust_trim(value) or len(value) > 128:
                fail(entry_id, f"a match of [[focus-area]] {name!r} has a value that is empty or over 128 characters")
            apps = rule.get("apps", [])
            if not isinstance(apps, list) or len(apps) > 32:
                fail(entry_id, f"apps of [[focus-area]] {name!r} lists at most 32 bundle ids")
            if said == ["heading"] and not apps:
                fail(entry_id, f"heading {value!r} of [[focus-area]] {name!r} is text on screen — say which apps it is about, with apps")
            for app in apps:
                if not isinstance(app, str) or len(app) > 128 or not re.fullmatch(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+(\.\*)?", app):
                    fail(entry_id, f'apps of [[focus-area]] {name!r} lists {app!r}, which is not a bundle id, nor one of two parts or more ending ".*"')
    if "focus-area" in ext.get("capabilities", []) and (
        parse_triplet(rust_trim(ext.get("min-lumi-version", ext.get("min_lumi_version", "")))) or (0, 0, 0)
    ) < (1, 122, 0):
        fail(entry_id, 'focus-area is told from Lumi 1.122.0 — an older Lumi refuses the manifest; set min-lumi-version to "1.122.0" or later')


def check_launcher(entry_id: str, manifest: dict):
    """`[launcher]`, the extension's app in Applications, held to Lumi's
    `manifest::launcher_of` with its sentences. None for a manifest without
    the `launcher` capability — and a `[launcher]` table without it is
    refused — else what the app is, worked out: `{name, icon, opens, window,
    tab, switch_on}`, for `check_launcher_targets` once the rest is read.

    The name is `[launcher] name`, trimmed and held to `app_name_refusal`
    and `file_name_refusal`; or else the extension's `name`, folded as the
    menu bar folds it, any `/` or `:` made a `-` and leading full stops
    taken off, held to `app_name_refusal` alone and refused with the key to
    set instead. The icon is a `.svg` under ui/ (that it ships is
    `check_ui`'s), never a Lucide name. `opens` is "page" (the default,
    which may name a `tab`), "window" (which names one), "run" or "none"
    (which name neither)."""
    ext = manifest["extension"]
    raw = manifest.get("launcher")
    # serde reads the table before anything is checked, so a key of the
    # wrong type refuses the manifest whatever the capabilities say.
    if raw is not None:
        if not isinstance(raw, dict):
            fail(entry_id, "[launcher] is a table: name, icon, opens, window, tab and switch-on")
        for key in ("name", "icon", "opens", "window", "tab"):
            if key in raw and not isinstance(raw[key], str):
                fail(entry_id, f"[launcher] {key} = {raw[key]!r} is not text")
        if "switch-on" in raw and "switch_on" in raw:
            fail(entry_id, "[launcher] says switch-on twice, once as switch_on — keep switch-on")
        for key in ("switch-on", "switch_on"):
            if key in raw and not isinstance(raw[key], bool):
                fail(entry_id, f"[launcher] switch-on = {raw[key]!r} is not true or false")
    if "launcher" not in ext.get("capabilities", []):
        if raw is not None:
            fail(
                entry_id,
                "[launcher] says what the extension's app in Applications is, which needs the launcher "
                "capability — add it to capabilities",
            )
        return None
    raw = raw or {}
    if "name" in raw:
        name = rust_trim(raw["name"])
        problem = app_name_refusal(name) or file_name_refusal(name)
        if problem:
            fail(entry_id, f"[launcher] name {problem}")
    else:
        folded = folded_name(ext.get("name", "")).replace("/", "-").replace(":", "-")
        name = folded.lstrip(".").lstrip(RUST_WHITESPACE)
        problem = app_name_refusal(name)
        if problem:
            fail(
                entry_id,
                f"the extension's name, as its app in Applications would carry it, {problem} — set "
                "[launcher] name to the name the app should have",
            )
    icon = rust_trim(raw.get("icon", ""))
    if icon:
        if icon.endswith(".svg"):
            if not is_valid_ui_path(icon):
                fail(entry_id, "[launcher] icon has to be an SVG file under ui/, as a command's icon file is")
        elif LUCIDE_RE.match(icon):
            fail(
                entry_id,
                f"[launcher] icon names the Lucide icon {icon}; an app's icon is a picture of the extension's "
                "own — point it at an SVG file under ui/",
            )
        else:
            fail(entry_id, "[launcher] icon has to be an SVG file under ui/, as a command's icon file is")
    window = rust_trim(raw.get("window", "")) or None
    tab = rust_trim(raw.get("tab", "")) or None
    opens = rust_trim(raw["opens"]) if "opens" in raw else "page"
    if opens == "page":
        if window:
            fail(entry_id, '[launcher] window says which window opening the app opens, which needs opens = "window"')
    elif opens == "window":
        if not window:
            fail(entry_id, '[launcher] opens = "window" needs window, the name of the [[window]] to open')
        if tab:
            fail(entry_id, '[launcher] tab says which tab of its page opening the app shows, which needs opens = "page"')
    elif opens == "run":
        if window or tab:
            fail(
                entry_id,
                "[launcher] opens = \"run\" hands the opening to the extension's own code, so it takes neither "
                "window nor tab",
            )
    elif opens == "none":
        # Nothing at all: for an extension whose being on is the whole of it
        # (a way to type, a muted microphone), where opening the app is a way
        # to switch it on and no more.
        if window or tab:
            fail(entry_id, '[launcher] opens = "none" opens nothing, so it takes neither window nor tab')
    else:
        fail(
            entry_id,
            f'[launcher] opens is {json.dumps(opens, ensure_ascii=False)}; it may be "page", "window", "run" or "none"',
        )
    if lumi_floor(ext) < LAUNCHER_SINCE:
        fail(
            entry_id,
            "the launcher capability, its [launcher] table and the launcher-shown event are read from Lumi "
            '1.89.0 — an older Lumi refuses the manifest; set min-lumi-version to "1.89.0" or later',
        )
    return {
        "name": name,
        "icon": icon or None,
        "opens": opens,
        "window": window,
        "tab": tab,
        "switch_on": raw.get("switch-on", raw.get("switch_on", True)),
    }


def check_launcher_targets(entry_id: str, manifest: dict, launcher, tabs: dict):
    """`manifest::launcher_targets`: what `[launcher] opens` names is the
    manifest's to open — a `window` some `[[window]]` answers to (a copy's
    name too) that is not placed beside a selection or under the menu bar
    item, which have nowhere to be without what they stand beside; and a
    `tab` its page draws, spelled as a call from it arrives (`:about`,
    `:page:<name>`, Lumi's `tab_labels::addressed`). `tabs` is what
    `check_tabs` answered."""
    if launcher is None:
        return
    if launcher["opens"] == "window":
        named = launcher["window"]
        answering = None
        for window in manifest.get("window", []):
            own = window.get("name", "")
            copies = window.get("copies")
            names = [f"{own}-{k}" for k in range(1, copies + 1)] if isinstance(copies, int) else [own]
            if named in names:
                answering = window
                break
        if answering is None:
            fail(entry_id, f"[launcher] window is {named}, which no [[window]] is called")
        if str(answering.get("position", "")).strip() in ("selection", "menu-bar-item"):
            fail(
                entry_id,
                f"[launcher] window is {named}, which Lumi places beside what opened it — beside a selection, "
                "or under the menu bar item — so opening the app has nowhere to put it",
            )
    elif launcher["opens"] == "page" and launcher["tab"]:
        tab = launcher["tab"]
        word = tab[1:] if tab.startswith(":") else None
        if word in BUILTIN_TABS:
            if tabs[word]["hidden"]:
                fail(
                    entry_id,
                    f"[launcher] tab is {tab}: the manifest hides the {BUILTIN_TABS[word]} tab, so its label "
                    "would never be seen",
                )
        elif word is not None and word.startswith("page:"):
            page = word[len("page:"):]
            if page not in [str(declared.get("name", "")) for declared in manifest.get("page", [])]:
                fail(entry_id, f"[launcher] tab is {tab}: the manifest declares no [[page]] named {page}")
        else:
            fail(
                entry_id,
                f"[launcher] tab is {tab}: {json.dumps(tab, ensure_ascii=False)} is not one of your tabs — name "
                "it as a call from it arrives: :about, :settings, :shortcuts, :changelog or :page:<name>",
            )


KNOWN_FOLDERS = ("pictures",)


def check_folders(entry_id: str, manifest: dict):
    """The [[folder]] declarations, held to Lumi's `manifest::parse`: a name
    in the window alphabet of at most MAX_FOLDER_NAME, said once; a label —
    required, since it is the review sheet's whole sentence about the
    folder — of one line of at most MAX_FOLDER_LABEL; at most MAX_FOLDERS.
    No path is a field at all: the person chooses the folder, in Lumi."""
    folders = manifest.get("folder", [])
    names = set()
    for folder in folders:
        name = folder.get("name", "")
        if not isinstance(name, str) or not NAME_RE.match(name) or len(name) > MAX_FOLDER_NAME:
            fail(entry_id, f"folder name {name!r} may hold only letters, digits, '-' and '_', up to {MAX_FOLDER_NAME} of them")
        if name in names:
            fail(entry_id, f"two folders are named {name}")
        names.add(name)
        label = str(folder.get("label", "")).strip()
        if not label:
            fail(entry_id, f"the folder {name} has no label — say what it is for, such as \"Save screenshots to\"")
        if len(label) > MAX_FOLDER_LABEL or any(ord(c) < 32 or ord(c) == 127 for c in label):
            fail(entry_id, f"the folder {name}'s label is one line of at most {MAX_FOLDER_LABEL} characters")
        # `manifest::KnownFolder`: one of macOS's own, never a path, and never
        # one macOS guards.
        default = str(folder.get("default", "")).strip()
        if default and default not in KNOWN_FOLDERS:
            fail(entry_id, f'the folder {name} defaults to {default!r}; a folder\'s default is "pictures" — or leave it out and the person chooses')
    if len(folders) > MAX_FOLDERS:
        fail(entry_id, f"the manifest declares {len(folders)} folders; at most {MAX_FOLDERS}")


# Lumi's `modifier_tap::token`: every spelling of each modifier a tap of
# modifiers may name, to the one Lumi keeps, in `Chord::TOKENS`' order.
TAP_SPELLINGS = {
    "fn": "Fn", "globe": "Fn",
    "ctrl": "Ctrl", "control": "Ctrl",
    "alt": "Alt", "option": "Alt", "opt": "Alt",
    "shift": "Shift",
    "super": "Super", "cmd": "Super", "command": "Super", "meta": "Super",
}
TAP_ORDER = ["Fn", "Ctrl", "Alt", "Shift", "Super"]


def tap_key(text):
    """A `[[shortcut]] key` that is a tap of modifiers — "tap+fn+shift" — as
    Lumi keeps it ("Tap+Fn+Shift"), and the refusal or None:
    `modifier_tap::resolve`'s rules, two or more modifiers, each once."""
    named = []
    for word in text.split("+")[1:]:
        kept = TAP_SPELLINGS.get(word.strip().lower())
        if kept is None:
            return None, f"\"{word}\" in \"{text}\" is not a modifier — a tap is two or more of fn, ctrl, alt, shift and cmd"
        if kept in named:
            return None, f"\"{text}\" names {word} twice"
        named.append(kept)
    if len(named) < 2:
        return None, (f"\"{text}\" is one modifier, and a tap needs two or more: fn alone is the 🌐 key's, "
                      "and a modifier alone is let go after every shortcut and capital letter")
    return "Tap+" + "+".join(m for m in TAP_ORDER if m in named), None


def check_shortcuts(entry_id: str, manifest: dict):
    """The [[shortcut]] declarations, held to Lumi's `manifest::parse`: each
    names a [[command]] of this manifest, once, with a key spelled the way
    `suggested-key` is and distinct from every other's; and `shortcuts-tab
    = false` only beside at least one of them, since a tab that would not be
    drawn cannot be hidden."""
    commands = {c.get("name", "") for c in manifest.get("command", [])}
    named, keys = set(), set()
    for shortcut in manifest.get("shortcut", []):
        command = str(shortcut.get("command", "")).strip()
        if not command:
            fail(entry_id, "a [[shortcut]] names no command")
        if command not in commands:
            fail(entry_id, f"a [[shortcut]] names the command {command!r}, which this manifest does not declare")
        if command in named:
            fail(entry_id, f"two [[shortcut]]s name the command {command}")
        named.add(command)
        key = str(shortcut.get("key", "")).strip()
        if key.lower().startswith("tap+"):
            spelled, why = tap_key(key)
        else:
            why = suggested_key_problem(key)
            spelled = "+".join(sorted(p.strip().lower() for p in key.split("+")))
        if why:
            fail(entry_id, f"shortcut for {command}: {why}")
        if spelled in keys:
            fail(entry_id, f"two [[shortcut]]s ask for {key} — one combination runs one command")
        keys.add(spelled)


def check_tabs(entry_id: str, manifest: dict):
    """`[tabs.<name>]` and the older keys that say the same things, held to
    Lumi's `manifest::tabs` — one set of rules asked of every one of Lumi's
    tabs, in the same order and the same sentences, so a tab Lumi adds is a
    line in BUILTIN_TABS and nothing here. Returns `{word: {label, page,
    hidden}}` for `declared_pages`."""
    ext = manifest.get("extension", {})
    raw = manifest.get("tabs", {})
    if not isinstance(raw, dict):
        fail(entry_id, "tabs is a table of tables: [tabs.changelog], [tabs.settings], …")
    tabs = {word: {"label": label, "page": None, "hidden": False} for word, label in BUILTIN_TABS.items()}
    spelled = {word: {"page": None, "hidden": None} for word in BUILTIN_TABS}
    offered = ", ".join(list(BUILTIN_TABS)[:-1]) + " and " + list(BUILTIN_TABS)[-1]

    def ui_path(key, path):
        if not is_valid_ui_path(path):
            fail(entry_id, f"{key} points at {path!r}, which is not a plain relative path into ui/")
        return path

    for word, table in raw.items():
        if word == "order":
            continue  # `[tabs] order`, checked below once the tabs are known
        if word not in BUILTIN_TABS:
            fail(entry_id, f"[tabs.{word}] is not one of Lumi's tabs — {offered} are")
        if not isinstance(table, dict):
            fail(entry_id, f"[tabs.{word}] is a table")
        key = f"[tabs.{word}]"
        label = str(table.get("label", "")).strip()
        if label:
            if len(label) > MAX_PAGE_LABEL:
                fail(entry_id, f"{key} label {label!r} is longer than {MAX_PAGE_LABEL} characters — it is a tab, and a tab holds a word or two")
            if label.lower() in RESERVED_PAGE_LABELS and label.lower() != BUILTIN_TABS[word].lower():
                fail(entry_id, f"{key} may not be labelled {label!r}: that is the name of another of Lumi's tabs, and Permissions is always Lumi's")
            tabs[word]["label"] = label
        page = str(table.get("page", "")).strip()
        if page:
            tabs[word]["page"] = ui_path(f"{key} page", page)
            spelled[word]["page"] = f"{key} page"
        if "hidden" in table:
            if not isinstance(table["hidden"], bool):
                fail(entry_id, f"{key} hidden = {table['hidden']!r} is not true or false")
            tabs[word]["hidden"] = table["hidden"]
            spelled[word]["hidden"] = f"{key} hidden"

    # The older spellings, each saying one thing a [tabs] field says.
    for word, keys in (("about", ("about",)), ("settings", ("settings-page", "settings_page"))):
        key = keys[0]
        value = next((str(ext[k]).strip() for k in keys if k in ext), "")
        if not value:
            continue
        if spelled[word]["page"]:
            fail(entry_id, f"{key} and {spelled[word]['page']} both name the {BUILTIN_TABS[word]} tab's page — keep one")
        tabs[word]["page"] = ui_path(key, value)
        spelled[word]["page"] = key
    for word, keys in (("settings", ("settings-tab", "settings_tab")), ("shortcuts", ("shortcuts-tab", "shortcuts_tab"))):
        key = keys[0]
        present = [k for k in keys if k in ext]
        if not present:
            continue
        shown = ext[present[0]]
        if not isinstance(shown, bool):
            fail(entry_id, f"{key} = {shown!r} is not true or false")
        if spelled[word]["hidden"]:
            fail(entry_id, f"{key} and {spelled[word]['hidden']} both say whether the {BUILTIN_TABS[word]} tab is drawn — keep one")
        tabs[word]["hidden"] = not shown
        spelled[word]["hidden"] = f"{key} = {'true' if shown else 'false'}"

    for word, decl in tabs.items():
        if not decl["hidden"]:
            continue
        hidden_key = spelled[word]["hidden"] or f"[tabs.{word}] hidden"
        if word == "about":
            fail(entry_id, f"{hidden_key}: the About tab cannot be hidden — it is where an extension's page opens when every other tab is gone")
        if spelled[word]["page"]:
            fail(entry_id, f"{hidden_key} hides the tab {spelled[word]['page']} draws in — leave one of them out")
        # Only the Shortcuts tab can be known empty from the manifest alone.
        if word == "shortcuts" and not manifest.get("shortcut"):
            fail(entry_id, f"{hidden_key} hides the {BUILTIN_TABS[word]} tab, and this manifest gives Lumi nothing to draw in it")

    # `[tabs] order`: the tabs drawn first, held to Lumi's `manifest::tab_order`
    # — Lumi's tab words or [[page]] names, each once, never a hidden tab, and
    # never a word that is both (Lumi 1.61.0).
    order = raw.get("order", [])
    if not isinstance(order, list) or not all(isinstance(entry, str) for entry in order):
        fail(entry_id, '[tabs] order is a list of tab names: ["settings", "about", …]')
    page_names = [str(page.get("name", "")) for page in manifest.get("page", [])]
    placed = []
    for entry in order:
        word = entry.strip()
        builtin, page = word in BUILTIN_TABS, word in page_names
        if builtin and page:
            fail(entry_id, f"[tabs] order names {word!r}, which is both one of Lumi's tabs and a [[page]] — rename the page")
        if builtin:
            if tabs[word]["hidden"]:
                fail(entry_id, f"[tabs] order names {word!r}, which [tabs.{word}] hidden takes away — leave one of them out")
            wire = word
        elif page:
            wire = f"page:{word}"
        else:
            fail(entry_id, f"[tabs] order names {word!r}, which is neither one of Lumi's tabs — {offered} are — nor a [[page]] of this manifest")
        if wire in placed:
            fail(entry_id, f"[tabs] order names {word!r} twice")
        placed.append(wire)

    # `default = true`: the one tab the page opens on, held to Lumi's rule
    # — one in the whole page, [[page]]s included, and never a tab the
    # manifest itself takes away.
    defaults = []
    for page in manifest.get("page", []):
        if "default" in page:
            if not isinstance(page["default"], bool):
                fail(entry_id, f"the page {page.get('name', '')}'s default = {page['default']!r} is not true or false")
            if page["default"]:
                defaults.append(f"the page {page.get('name', '')}")
    for word in BUILTIN_TABS:
        table = raw.get(word, {})
        if "default" not in table:
            continue
        key = f"[tabs.{word}] default"
        if not isinstance(table["default"], bool):
            fail(entry_id, f"{key} = {table['default']!r} is not true or false")
        if not table["default"]:
            continue
        if tabs[word]["hidden"]:
            fail(entry_id, f"{key} opens the page on the {BUILTIN_TABS[word]} tab, which this manifest hides")
        if word == "shortcuts" and not tabs[word]["page"] and not manifest.get("shortcut"):
            fail(entry_id, f"{key} opens the page on the {BUILTIN_TABS[word]} tab, and this manifest gives Lumi nothing to draw in it")
        defaults.append(key)
    if len(defaults) > 1:
        fail(entry_id, f"{defaults[0]} and {defaults[1]} both say default = true — a page opens on one tab, keep one")

    seen = [str(page.get("label", "")).strip() or page.get("name", "") for page in manifest.get("page", [])]
    seen = [label.lower() for label in seen]
    for decl in tabs.values():
        if decl["hidden"]:
            continue
        if decl["label"].lower() in seen:
            fail(entry_id, f"two tabs are labelled {decl['label']!r}")
        seen.append(decl["label"].lower())
    return tabs


def check_sheets(entry_id: str, manifest: dict):
    """The [[sheet]]s, held to Lumi's `manifest::parse`: at most MAX_SHEETS,
    the window-name alphabet up to 64 characters, no name twice, and a plain
    path under ui/. Sizes are clamped by Lumi, never refused, so only their
    type is checked here."""
    sheets = manifest.get("sheet", [])
    if len(sheets) > MAX_SHEETS:
        fail(entry_id, f"the manifest declares {len(sheets)} sheets — at most {MAX_SHEETS}")
    names = set()
    for sheet in sheets:
        name = sheet.get("name", "")
        if not NAME_RE.match(name) or len(name) > 64:
            fail(entry_id, f"sheet name {name!r} may hold only letters, digits, '-' and '_', up to 64 of them")
        if name in names:
            fail(entry_id, f"two sheets are named {name}")
        names.add(name)
        path = str(sheet.get("path", "")).strip() or "index.html"
        if not is_valid_ui_path(path):
            fail(entry_id, f"the sheet {name} points at {path!r}, which is not a plain relative path")
        for side in ("width", "height"):
            value = sheet.get(side, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                fail(entry_id, f"the sheet {name}'s {side} = {value!r} is not a number")


def check_page_tabs(entry_id: str, manifest: dict):
    """The [[page]] tabs, held to Lumi's `manifest::parse`: at most
    MAX_PAGES, the window-name alphabet up to 64 characters, a label of at
    most MAX_PAGE_LABEL that is none of Lumi's own three tabs, and no name
    or label twice. The reserved labels are the reach wall — a second
    Permissions tab would be the developer's words beside the list Lumi
    draws — so they are refused here too rather than left to the install."""
    pages = manifest.get("page", [])
    if len(pages) > MAX_PAGES:
        fail(entry_id, f"the manifest declares {len(pages)} pages — {MAX_PAGES} tabs fit beside About, Settings and Permissions")
    names, labels = set(), set()
    for page in pages:
        name = page.get("name", "")
        if not NAME_RE.match(name) or len(name) > 64:
            fail(entry_id, f"page name {name!r} may hold only letters, digits, '-' and '_', up to 64 of them")
        if name in names:
            fail(entry_id, f"two pages are named {name}")
        names.add(name)
        label = str(page.get("label", "")).strip() or name
        if len(label) > MAX_PAGE_LABEL:
            fail(entry_id, f"the page {name}'s label {label!r} is longer than {MAX_PAGE_LABEL} characters")
        if label.lower() in RESERVED_PAGE_LABELS:
            fail(entry_id, f"the page {name} may not be labelled {label!r}: that is one of Lumi's own tabs")
        if label.lower() in labels:
            fail(entry_id, f"two pages are labelled {label!r}")
        labels.add(label.lower())
        for switch in ("focus", "fn-key", "function-keys"):
            if not isinstance(page.get(switch, False), bool):
                fail(entry_id, f"the page {name}'s {switch} = {page.get(switch)!r} is not true or false")


def declared_pages(entry_id: str, manifest: dict) -> list:
    """Every ui/ page the manifest names outside [[window]], as (noun, path):
    a page drawn in one of Lumi's tabs, each [[page]] and [[sheet]], and the
    installer.
    Lumi's installer refuses a package naming a page it does not ship — a
    tab opening on a 404, an Install button that opens nothing — so they are
    held to the window rule here, in both halves: a plain path, and a file
    that is actually there. The tabs are read through `check_tabs`, so the
    older keys and [tabs] land in one list."""
    pages = []
    for word, decl in check_tabs(entry_id, manifest).items():
        if decl["page"]:
            pages.append((f"{BUILTIN_TABS[word]} tab's page", decl["page"]))
    for page in manifest.get("page", []):
        path = str(page.get("path", "")).strip() or "index.html"
        pages.append((f"page {page.get('name', '')}", path))
    for sheet in manifest.get("sheet", []):
        path = str(sheet.get("path", "")).strip() or "index.html"
        pages.append((f"sheet {sheet.get('name', '')}", path))
    install = manifest.get("install")
    if install is not None:
        page = str(install.get("page", "")).strip()
        if page:
            pages.append(("installer page", page))
    return pages


def build_wasm(entry_id: str, crate: Path, private: bool = False) -> Path:
    """The entry's wasm, built from its source. A private entry's
    diagnostics are one line each (`--message-format=short`): the build
    runs in a public repository's Actions, whose logs anyone can read, and
    rustc's own format quotes the source lines a warning or an error is
    about — the closed source, a few lines at a time."""
    cargo_toml = crate / "Cargo.toml"
    if not cargo_toml.exists():
        fail(entry_id, f"no Cargo.toml at {cargo_toml}")
    with open(cargo_toml, "rb") as f:
        package = tomllib.load(f).get("package", {}).get("name", "")
    if not package:
        fail(entry_id, "Cargo.toml names no [package]")
    target_dir = BUILD / entry_id
    subprocess.run(
        [
            "cargo", "build", "--release",
            "--target", "wasm32-wasip2",
            "--manifest-path", str(cargo_toml),
            "--target-dir", str(target_dir),
            *(["--message-format=short"] if private else []),
        ],
        check=True,
    )
    wasm = target_dir / "wasm32-wasip2" / "release" / f"{package.replace('-', '_')}.wasm"
    if not wasm.exists():
        fail(entry_id, f"the build produced no {wasm.name}")
    return wasm


def build_web(entry_id: str, crate: Path, entry: dict) -> Path:
    """An entry's `web = "<dir>"`: a front end written in a framework and
    compiled, the way the Rust is. Reviewers read the TypeScript; the
    bundle Lumi runs is built from exactly that source, here, rather than
    committed — a committed minified bundle is a binary swapped past
    review, which is why the store refused framework front ends until it
    could build them itself.

    The build is held to three things that make it the reviewed build:
    - the lockfile, `--frozen-lockfile`: dependencies are the pinned ones
      the pull request showed, never whatever the registry resolves today;
    - `--ignore-scripts`: no dependency's install script runs, only the
      entry's own `build` script, which is reviewed source;
    - pnpm itself pinned through the `packageManager` field, via corepack,
      so the tool that reads the lockfile is the one that wrote it.
    It still runs the author's build and the build tool's code, which is
    why it happens only in a job that holds nothing (see publish.yml).

    Answers the built tree: `<web>/dist`, the Vite default, copied to a
    fresh directory so nothing from an earlier build survives into this
    one."""
    if not isinstance(entry["web"], str):
        fail(entry_id, "web must be a directory name")
    web = (crate / entry["web"]).resolve()
    # `is_relative_to`, not a string prefix: `ext/a` is a prefix of `ext/ab`.
    if web == crate or not web.is_relative_to(crate):
        fail(entry_id, f"web escapes the extension's directory: {web}")
    for needed in ("package.json", "pnpm-lock.yaml"):
        if not (web / needed).is_file():
            fail(entry_id, f"web/ has no {needed}; a store build installs from the lockfile only")
    with open(web / "package.json", "rb") as f:
        package = json.load(f)
    if not str(package.get("packageManager", "")).startswith("pnpm@"):
        fail(entry_id, 'web/package.json must pin pnpm: "packageManager": "pnpm@<version>"')
    if "build" not in package.get("scripts", {}):
        fail(entry_id, "web/package.json has no build script")
    committed = crate / "ui"
    if committed.exists():
        fail(
            entry_id,
            "ui/ is built from web/ for this entry and must not be committed — "
            "a committed bundle is exactly what the build exists to replace",
        )
    dist = web / "dist"
    if dist.exists():
        import shutil

        shutil.rmtree(dist)
    subprocess.run(["corepack", "pnpm", "install", "--frozen-lockfile", "--ignore-scripts"], cwd=web, check=True)
    subprocess.run(["corepack", "pnpm", "run", "build"], cwd=web, check=True)
    if not dist.is_dir():
        fail(entry_id, "the web build produced no dist/")
    out = BUILD / entry_id / "ui"
    copy_tree(entry_id, dist, out)
    return out


def copy_tree(entry_id: str, source: Path, dest: Path):
    """Copy a built ui/ tree file by file, refusing anything that is not a
    plain file or directory. A symlink here would be packed as a link — or
    followed, reading a file from outside the tree into the package."""
    import shutil

    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if path.is_symlink():
            fail(entry_id, f"the built ui/{rel.as_posix()} is a symlink")
        if path.is_dir():
            (dest / rel).mkdir(parents=True, exist_ok=True)
        elif path.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest / rel)
        else:
            fail(entry_id, f"the built ui/{rel.as_posix()} is not a plain file")


def ui_members(entry_id: str, ui_dir: Path) -> list:
    """Every file under ui/, as (arcname, path), sorted for the
    reproducible pack — and held to the installer's own alphabet and
    ceilings, so a publish that would be refused at install fails here,
    naming the file."""
    if not ui_dir.is_dir():
        return []
    members = []
    total = 0
    for path in sorted(ui_dir.rglob("*")):
        rel = path.relative_to(ui_dir).as_posix()
        # Checked before `is_file`, which follows a link: `gettarinfo` in
        # `pack` would record the link itself, pointing wherever it points.
        if path.is_symlink():
            fail(entry_id, f"ui/{rel} is a symlink; a package holds plain files only")
        if not path.is_file():
            continue
        if not is_valid_ui_path(rel):
            fail(entry_id, f"ui/{rel} is not a plain relative path Lumi would accept")
        size = path.stat().st_size
        if size > MAX_UI_FILE:
            fail(entry_id, f"ui/{rel} is {size} bytes; the installer caps a ui file at {MAX_UI_FILE}")
        total += size
        members.append((f"ui/{rel}", path))
    if len(members) > MAX_UI_FILES:
        fail(entry_id, f"{len(members)} ui files; the installer caps a package at {MAX_UI_FILES}")
    if total > MAX_UI_TOTAL:
        fail(entry_id, f"the ui tree is {total} bytes; the installer caps it at {MAX_UI_TOTAL}")
    return members


def without_comments(entry_id: str, text: str) -> bytes:
    """A manifest with its comments taken out, for a private entry's
    package. The package is public — anybody can unpack it — and a
    manifest's comments are its author's notes on the source, which for a
    closed-source entry stays closed.

    Every `#` outside a string starts a comment that runs to the end of its
    line: basic, literal and multi-line strings are read past, so `"#378add"`
    keeps its `#`. A line that was only a comment goes, and runs of blank
    lines close up to one; inside a multi-line string nothing is touched.
    Held to the source afterwards: the result must parse to the same
    document, or the pack fails rather than ship a manifest that says
    something else."""
    lines = []  # (text, inside a multi-line string at its start, a comment came off it)
    line: list = []
    protected = cut = False
    state = None  # the open string's delimiter, or None
    at, end = 0, len(text)
    while at < end:
        c = text[at]
        if c == "\n":
            lines.append(("".join(line), protected, cut))
            line, cut = [], False
            protected = state in ('"""', "'''")
            at += 1
        elif state is None:
            if c == "#":
                while at < end and text[at] != "\n":
                    at += 1
                while line and line[-1] in " \t":
                    line.pop()
                cut = True
                continue
            state = next((q for q in ('"""', "'''", '"', "'") if text.startswith(q, at)), None)
            taken = len(state) if state else 1
            line.append(text[at : at + taken])
            at += taken
        elif c == "\\" and state in ('"', '"""'):
            line.append(text[at : at + 2])
            at += 2
        elif text.startswith(state, at):
            # A multi-line string may end with up to two quotes of its own
            # before its closing three.
            taken = len(state)
            while len(state) == 3 and taken < 5 and text.startswith(state[0], at + taken):
                taken += 1
            line.append(text[at : at + taken])
            at += taken
            state = None
        else:
            line.append(c)
            at += 1
    lines.append(("".join(line), protected, cut))

    kept: list = []
    for content, inside, was_cut in lines:
        blank = not inside and content.strip() == ""
        if blank and (was_cut or not kept or kept[-1] == ""):
            continue
        kept.append("" if blank else content)
    while kept and kept[-1] == "":
        kept.pop()
    bare = "\n".join(kept) + "\n"
    if tomllib.loads(bare) != tomllib.loads(text):
        fail(entry_id, "manifest.toml reads differently with its comments taken out; the package is not packed")
    return bare.encode("utf-8")


def pack(
    entry_id: str,
    manifest_path: Path,
    wasm_path: Path,
    icon_path,
    ui_dir: Path,
    strip_comments: bool = False,
) -> bytes:
    """A reproducible tarball: fixed metadata, fixed order, no gzip
    timestamp — the same members always pack to the same bytes. The
    members are not always the same: `extension.wasm` comes out of
    whatever Rust the runner has, and two runner images build one source
    into two different components. That is why a published version is
    never packed again (`carried`).

    `CHANGELOG.md` rides in the package as well as being published beside
    it: Lumi's Changelog tab reads the installed copy's, so it says what
    that Mac has and needs neither the store nor the network. It is the
    reviewed source's file, already held to `changelog_of` before this
    runs; a Lumi older than the tab ignores the member.

    `strip_comments`: a private entry's manifest goes in without its
    comments (`without_comments`)."""
    buffer = io.BytesIO()
    members = [("manifest.toml", manifest_path)]
    if icon_path is not None:
        members.append(("icon.svg", icon_path))
    changelog = manifest_path.parent / "CHANGELOG.md"
    if changelog.is_file():
        members.append(("CHANGELOG.md", changelog))
    members.extend(ui_members(entry_id, ui_dir))
    members.append(("extension.wasm", wasm_path))
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for arcname, path in members:
            info = tar.gettarinfo(path, arcname=arcname)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = 0
            info.mode = 0o644
            if arcname == "manifest.toml" and strip_comments:
                data = without_comments(entry_id, path.read_text(encoding="utf-8"))
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                continue
            with open(path, "rb") as f:
                tar.addfile(info, f)
    import gzip

    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as gz:
        gz.write(buffer.getvalue())
    return out.getvalue()


def sign(entry_id: str, package_path: Path):
    if not KEY_FILE or not Path(KEY_FILE).exists():
        fail(
            entry_id,
            "there are extensions to sign and no store key — add the "
            "STORE_SIGNING_KEY secret (README: Owner setup)",
        )
    subprocess.run(
        [
            "minisign", "-S",
            "-s", KEY_FILE,
            "-x", str(package_path) + ".sig",
            "-t", f"lumi-store {entry_id}",
            "-m", str(package_path),
        ],
        check=True,
    )


def serving() -> dict:
    """The index the store serves now, by id — `PUBLISHED_DIR/index.json`.
    Empty when the run was not told where it is, or nothing is published
    yet."""
    if not PUBLISHED_DIR:
        return {}
    path = Path(PUBLISHED_DIR) / "index.json"
    if not path.is_file():
        return {}
    return {row["id"]: row for row in json.loads(path.read_text(encoding="utf-8"))}


def sources_sha256(entry_id: str, crate: Path, ext: dict) -> str:
    """A fingerprint of what the package is made from: every file git
    tracks in the entry's source, by path and content — except the store
    page's own, `STORE.md` and the folders the screenshots live in, which
    change without a new version (`screenshots_of`).

    Read from git, never the disk, so a build's leftovers (target/,
    node_modules/, a web build) do not count; and from the commit main
    pins, so the check job and the sign job get the same answer."""
    listed = subprocess.run(
        ["git", "-C", str(crate), "ls-files", "-s", "-z"],
        capture_output=True,
        check=False,
    )
    if listed.returncode != 0:
        fail(entry_id, f"git cannot list the source at {crate}: {listed.stderr.decode(errors='replace').strip()}")
    page_files = {"STORE.md"}
    page_folders = set()
    shots = ext.get("screenshots", [])
    for shot in shots if isinstance(shots, list) else []:
        if not isinstance(shot, str):
            continue  # screenshots_of refuses it, by name
        folder = shot.rpartition("/")[0]
        if folder:
            page_folders.add(folder + "/")
        else:
            page_files.add(shot)
    rows = []
    for record in listed.stdout.split(b"\0"):
        if not record:
            continue
        stat, _, path = record.decode("utf-8").partition("\t")
        if path in page_files or any(path.startswith(folder) for folder in page_folders):
            continue
        mode, blob, _ = stat.split(" ")
        rows.append(f"{path}\0{mode}\0{blob}")
    return hashlib.sha256("\n".join(sorted(rows)).encode("utf-8")).hexdigest()


def carried(entry_id: str, version: str, sources: str, row: "dict | None") -> "Path | None":
    """The package this version was first published as, when the store
    already serves it — its signature lies beside it, as `.sig`.

    A published version is never packed again. Its URL is named by the
    version and is cached as one file — what serves the store keeps a file
    for a year — while the signature is a second file, cached on its own.
    Packed again, the wasm comes out different (`pack`), and a cache that
    holds the old package beside the new signature hands Lumi a pair that
    does not verify: "not signed by the extension store". Carried, a
    publish that changes nothing about an extension — release notes, a
    picture, another extension — leaves its two files byte for byte.

    The other side of that: a source that changed under a version already
    out would never ship. So a version is held to the sources it was
    published from (`sources_sha256`), and moving them without a new
    version stops the run — on the pull request, in check.yml, before any
    merge. A row from before the fingerprint was recorded is carried as
    it is, and recorded from then on."""
    if row is None or row.get("version") != version:
        return None
    was = row.get("sourcesSha256")
    if was and was != sources:
        fail(
            entry_id,
            f"{version} is already published, and its source has changed since; a published "
            "version is never packed again, so give the change a version of its own "
            "(manifest.toml, Cargo.toml, web/package.json, CHANGELOG.md)",
        )
    name = f"{entry_id}-{version}.tar.gz"
    package = Path(PUBLISHED_DIR) / name
    if not package.is_file() or not package.with_name(name + ".sig").is_file():
        fail(entry_id, f"the store's index lists {version}, and the store has no {name} with its signature")
    return package


def listed_entries() -> list:
    """The reviewed list — the only place any mode learns which
    extensions exist. Never read from a build's output."""
    with open(ROOT / "extensions.toml", "rb") as f:
        listed = tomllib.load(f).get("extension", [])
    for entry in listed:
        entry_id = entry.get("id", "") or sys.exit("error: an entry has no id")
        if not ID_RE.match(entry_id) or entry_id.startswith("."):
            fail(entry_id, "the listed id is not one Lumi would accept")
        category = entry.get("category", "")
        if category not in CATEGORIES:
            fail(entry_id, f"category {category!r} is not one of the store's: {', '.join(CATEGORIES)}")
        if not isinstance(entry.get("featured", False), bool):
            fail(entry_id, "featured is true or false")
        if not isinstance(entry.get("beta", False), bool):
            fail(entry_id, "beta is true or false")
        if not isinstance(entry.get("private", False), bool):
            fail(entry_id, "private is true or false")
        if not isinstance(entry.get("follow", False), bool):
            fail(entry_id, "follow is true or false")
        # Following moves a pin with nobody reviewing the commit: only for
        # the owner's own source, whose `main` the owner alone pushes to.
        if entry.get("follow") and not entry.get("private"):
            fail(entry_id, "follow = true is for a first-party private entry only; a third-party pin moves in a reviewed pull request")
    return listed


def fetched(entry: dict) -> bool:
    """Whether a private entry's source is checked out. A submodule
    `update = none` leaves an empty directory behind, so the manifest is
    the test."""
    return (ROOT / entry["path"] / entry.get("subdir", ".") / "manifest.toml").is_file()


def require_fetched(entry: dict):
    if entry.get("private") and not fetched(entry):
        fail(
            entry["id"],
            "private source is not checked out; scripts/fetch-private.sh fetches it "
            "with the deploy key, and publishing without it would drop it from the store",
        )


def sources(entry: dict):
    """One entry's reviewed source, validated: where it lives, its
    manifest, and the icon that ships beside the wasm. The ui/ is checked
    separately (`check_ui`), once it is known which tree is packed."""
    entry_id = entry["id"]
    crate = (ROOT / entry["path"] / entry.get("subdir", ".")).resolve()
    # A submodule path that escapes the checkout is a listing lying
    # about where its source lives.
    if not str(crate).startswith(str(ROOT)):
        fail(entry_id, f"path escapes the repository: {crate}")
    manifest_path = crate / "manifest.toml"
    if not manifest_path.exists():
        fail(entry_id, f"no manifest.toml at {crate}")
    with open(manifest_path, "rb") as f:
        manifest = tomllib.load(f)
    ext = check_manifest(entry_id, manifest)
    check_open_source(entry, ext)
    # In the package (signed, what the app trusts) AND beside it (a
    # plain URL for the store page) — the same split as capabilities:
    # the page shows a claim, the app reads the verified copy.
    icon_path = crate / "icon.svg"
    icon = icon_path if icon_path.exists() else None
    return crate, manifest_path, manifest, ext, icon


def check_open_source(entry: dict, ext: dict):
    """The store's own rule, beside Lumi's: an extension that declares
    `text-input` sees every key the person types, so anybody must be able to
    read what it does with them. Lumi's sandbox already keeps it from
    sending a key anywhere (no `network`, no `ai`, a sealed run); this is the
    second half, the one a person can check. A `private = true` entry is
    closed source by definition, so it may not declare the word — and every
    other entry is built here from a source this repository, or a submodule
    fetched with no secret, makes public. Lumi does not ask it of a package
    installed from a file, which no store vouches for."""
    if "text-input" in ext.get("capabilities", []) and entry.get("private"):
        fail(
            entry["id"],
            "declares text-input, which only an extension whose source is public may — "
            "every key typed passes through it; list it from a public repository",
        )


def published(entry_id: str, data: bytes, ext: str) -> str:
    """`data` written into the output as `<id>-<sha256[:12]>.<ext>`, and
    its URL: a name that changes whenever the bytes do."""
    name = f"{entry_id}-{hashlib.sha256(data).hexdigest()[:12]}.{ext}"
    (DIST / name).write_bytes(data)
    return f"{BASE_URL}/{name}"


def media_slots() -> dict:
    """`store-media/slots.json`'s slots, checked: each with a cover size and,
    when it takes a clip, the clip's size and ceilings."""
    path = media_dir() / "slots.json"
    if not path.exists():
        return {}  # a store with no slots: any media folder is then refused as unknown
    try:
        slots = json.loads(path.read_text())["slots"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"error: store-media/slots.json: {e}")
    for name, slot in slots.items():
        ok = (
            re.fullmatch(r"[a-z0-9][a-z0-9-]*", name)
            and isinstance(slot.get("cover"), dict)
            and all(isinstance(slot["cover"].get(k), int) and slot["cover"][k] > 0 for k in ("width", "height", "maxBytes"))
            and (
                "preview" not in slot
                or all(isinstance(slot["preview"].get(k), (int, float)) and slot["preview"][k] > 0 for k in ("width", "height", "maxBytes", "maxSeconds"))
            )
        )
        if not ok:
            sys.exit(f"error: store-media/slots.json: the slot {name!r} is not a slot")
    return slots


def png_size(data: bytes):
    """A PNG's (width, height) from its IHDR, or None."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def jpeg_size(data: bytes):
    """A JPEG's (width, height) from its first frame header, or None."""
    if data[:3] != b"\xff\xd8\xff":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + length
    return None


def mp4_info(data: bytes):
    """An MP4's (seconds, width, height) read from its boxes — `mvhd` for the
    length, the first `tkhd` with a size for the picture — or None when it is
    not one. No ffmpeg: the check job reads the bytes it was given."""
    if data[4:8] != b"ftyp":
        return None

    def boxes(start: int, end: int):
        i = start
        while i + 8 <= end:
            size = int.from_bytes(data[i:i + 4], "big")
            kind = data[i + 4:i + 8]
            head = 8
            if size == 1:
                size = int.from_bytes(data[i + 8:i + 16], "big")
                head = 16
            elif size == 0:
                size = end - i
            if size < head or i + size > end:
                return
            yield kind, i + head, i + size
            i += size

    seconds = width = height = None
    for kind, body, end in boxes(0, len(data)):
        if kind != b"moov":
            continue
        for kind2, body2, end2 in boxes(body, end):
            if kind2 == b"mvhd":
                version = data[body2]
                if version == 1:
                    timescale = int.from_bytes(data[body2 + 20:body2 + 24], "big")
                    duration = int.from_bytes(data[body2 + 24:body2 + 32], "big")
                else:
                    timescale = int.from_bytes(data[body2 + 12:body2 + 16], "big")
                    duration = int.from_bytes(data[body2 + 16:body2 + 20], "big")
                seconds = duration / timescale if timescale else None
            elif kind2 == b"trak" and width is None:
                for kind3, body3, end3 in boxes(body2, end2):
                    if kind3 == b"tkhd":
                        w = int.from_bytes(data[end3 - 8:end3 - 4], "big") >> 16
                        h = int.from_bytes(data[end3 - 4:end3], "big") >> 16
                        if w and h:
                            width, height = w, h
    if seconds is None or width is None:
        return None
    return seconds, width, height


def focus_ok(data: bytes) -> bool:
    """A focus track: `{fps, step, points: [[x, y], …]}`, every point inside
    the clip (0..1). The pane beside the clip follows it; nothing else."""
    try:
        track = json.loads(data)
    except ValueError:
        return False
    if not isinstance(track, dict) or set(track) != {"fps", "step", "points"}:
        return False
    fps, step, points = track["fps"], track["step"], track["points"]
    if not (isinstance(fps, int) and 1 <= fps <= 120 and isinstance(step, int) and 1 <= step <= 30):
        return False
    return (
        isinstance(points, list)
        and 0 < len(points) <= 4000
        and all(
            isinstance(p, list) and len(p) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in p)
            for p in points
        )
    )


def media_of(entry_id: str, slots: dict) -> dict:
    """`store-media/<id>/`, checked against the slots: `{slot: {kind: (bytes,
    ext)}}` — an empty dict for an extension with none. A folder or file the
    store does not know fails the pull request rather than being skipped."""
    folder = media_dir() / entry_id
    if not folder.exists():
        return {}
    if folder.is_symlink() or not folder.is_dir():
        fail(entry_id, "store-media/<id> is a folder of slots")
    media = {}
    for slot_dir in sorted(folder.iterdir()):
        slot = slots.get(slot_dir.name)
        if slot is None or slot_dir.is_symlink() or not slot_dir.is_dir():
            fail(entry_id, f"store-media: {slot_dir.name!r} is not a slot in store-media/slots.json")
        found = {}
        for path in sorted(slot_dir.iterdir()):
            known = MEDIA_FILES.get(path.name)
            if known is None or path.is_symlink() or not path.is_file():
                fail(entry_id, f"store-media/{slot_dir.name}: {path.name!r} is not one of {', '.join(MEDIA_FILES)}")
            kind, ext = known
            if kind in found:
                fail(entry_id, f"store-media/{slot_dir.name}: more than one {kind}")
            found[kind] = (path.read_bytes(), ext)
        where = f"store-media/{slot_dir.name}"
        if "cover" not in found:
            fail(entry_id, f"{where}: a slot's media starts with its cover")
        cover, ext = found["cover"]
        want = (slot["cover"]["width"], slot["cover"]["height"])
        size = png_size(cover) if ext == "png" else jpeg_size(cover)
        if size is None:
            fail(entry_id, f"{where}: the cover is not the {ext.upper()} it is named")
        if size != want:
            fail(entry_id, f"{where}: the cover is {size[0]}×{size[1]}; this slot takes {want[0]}×{want[1]}")
        if len(cover) > slot["cover"]["maxBytes"]:
            fail(entry_id, f"{where}: the cover is {len(cover)} bytes; this slot takes {slot['cover']['maxBytes']}")
        if "preview" in found:
            if "preview" not in slot:
                fail(entry_id, f"{where}: this slot takes no clip")
            clip = found["preview"][0]
            info = mp4_info(clip)
            if info is None:
                fail(entry_id, f"{where}: the preview is not an MP4")
            seconds, w, h = info
            p = slot["preview"]
            if (w, h) != (p["width"], p["height"]):
                fail(entry_id, f"{where}: the preview is {w}×{h}; this slot takes {p['width']}×{p['height']}")
            if seconds > p["maxSeconds"]:
                fail(entry_id, f"{where}: the preview runs {seconds:.1f} s; this slot takes {p['maxSeconds']}")
            if len(clip) > p["maxBytes"]:
                fail(entry_id, f"{where}: the preview is {len(clip)} bytes; this slot takes {p['maxBytes']}")
        if "focus" in found:
            if "preview" not in found:
                fail(entry_id, f"{where}: a focus track goes with a preview")
            data = found["focus"][0]
            if len(data) > MAX_FOCUS or not focus_ok(data):
                fail(entry_id, f"{where}: the focus track is not {{fps, step, points: [[x, y], …]}} with every point in 0..1")
        media[slot_dir.name] = found
    return media


def screenshots_of(entry_id: str, crate: Path, ext: dict) -> list:
    """`[extension] screenshots`, as (path, kind) pairs, read from the
    reviewed crate — never from a web build's output, the way icon.svg is
    read. Held to the store's ceilings and to what the bytes actually are,
    not to what the file is called."""
    declared = ext.get("screenshots", [])
    if not isinstance(declared, list) or not all(isinstance(one, str) for one in declared):
        fail(entry_id, "screenshots is a list of paths")
    if len(declared) > MAX_SCREENSHOTS:
        fail(entry_id, f"{len(declared)} screenshots; the store shows at most {MAX_SCREENSHOTS}")
    shots = []
    for declared_path in declared:
        if not is_valid_ui_path(declared_path):
            fail(entry_id, f"the screenshot {declared_path!r} is not a plain relative path")
        path = crate / declared_path
        if not path.is_file() or path.is_symlink():
            fail(entry_id, f"the screenshot {declared_path} does not exist")
        size = path.stat().st_size
        if size > MAX_SCREENSHOT:
            fail(entry_id, f"the screenshot {declared_path} is {size} bytes; the store takes {MAX_SCREENSHOT}")
        with open(path, "rb") as f:
            head = f.read(8)
        kind = next((k for magic, k in SCREENSHOT_KINDS.items() if head.startswith(magic)), None)
        if kind is None:
            fail(entry_id, f"the screenshot {declared_path} is not a PNG or a JPEG")
        shots.append((path, kind))
    return shots


def video_of(entry_id: str, ext: dict):
    """`[extension] video`'s YouTube id, or None when it has none.

    The links YouTube hands out are accepted as they are — Share's
    `https://youtu.be/<id>` (its `?si=` and `?t=` included), the address
    bar's `https://www.youtube.com/watch?v=<id>`, and `/embed/<id>` — and
    nothing else is: a channel, a playlist or a Short is refused by name.
    A Short is vertical, and every frame the store draws is landscape."""
    declared = ext.get("video")
    if declared is None:
        return None
    wanted = 'video is a link to one YouTube video, such as "https://youtu.be/…"'
    if not isinstance(declared, str) or not declared.strip():
        fail(entry_id, wanted)
    url = urllib.parse.urlsplit(declared.strip())
    host = (url.hostname or "").lower()
    if url.scheme != "https" or host not in VIDEO_HOSTS:
        fail(entry_id, f"{wanted}; {declared!r} is not")
    if host == "youtu.be":
        candidate = url.path.removeprefix("/")
    elif url.path == "/watch":
        candidate = (urllib.parse.parse_qs(url.query).get("v") or [""])[0]
    elif url.path.startswith("/embed/"):
        candidate = url.path.removeprefix("/embed/")
    else:
        candidate = ""
    if not YOUTUBE_ID_RE.fullmatch(candidate):
        fail(entry_id, f"{wanted}; {declared!r} is not")
    return candidate


def video_poster(entry_id: str, youtube_id: str) -> bytes:
    """The picture a video is drawn with before it plays: YouTube's own,
    the largest it has (`VIDEO_POSTERS`), held to a screenshot's ceiling
    and to being a JPEG. Asked on every run, a check included — the check
    is where a mistyped id is caught — and published by its content, so a
    picture YouTube regenerates is a new file rather than a stale cache.

    The host is fixed and the id has already matched `YOUTUBE_ID_RE`, so
    nothing an author writes reaches this URL but eleven checked letters."""
    for size in VIDEO_POSTERS:
        url = f"https://i.ytimg.com/vi/{youtube_id}/{size}.jpg"
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read(MAX_SCREENSHOT + 1)
        except urllib.error.HTTPError as err:
            if err.code == 404:
                continue
            fail(entry_id, f"YouTube answered {err.code} for the picture of video {youtube_id}; run it again")
        except (urllib.error.URLError, TimeoutError) as err:
            fail(entry_id, f"YouTube did not answer for the picture of video {youtube_id} ({err}); run it again")
        if len(data) > MAX_SCREENSHOT:
            fail(entry_id, f"YouTube's picture of video {youtube_id} is over {MAX_SCREENSHOT} bytes")
        if not data.startswith(b"\xff\xd8\xff"):
            fail(entry_id, f"YouTube's picture of video {youtube_id} is not a JPEG")
        return data
    fail(entry_id, f"YouTube has no video {youtube_id} — check the link in video")


def store_text(entry_id: str, path: Path, most: int):
    """A store-only text file's contents, or None when it is absent. Text
    a page will draw, so it is held to being text: a plain file, UTF-8,
    no NUL, under the ceiling."""
    name = path.name
    if not path.exists():
        return None
    if not path.is_file() or path.is_symlink():
        fail(entry_id, f"{name} is not a plain file")
    data = path.read_bytes()
    if len(data) > most:
        fail(entry_id, f"{name} is {len(data)} bytes; the store takes {most}")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        fail(entry_id, f"{name} is not UTF-8")
    if "\x00" in text:
        fail(entry_id, f"{name} has a NUL byte in it")
    return text


def details_of(entry_id: str, crate: Path):
    """`STORE.md`'s bytes, from the reviewed crate, or None when it has
    none."""
    text = store_text(entry_id, crate / "STORE.md", MAX_DETAILS)
    if text is None:
        return None
    if not text.strip():
        fail(entry_id, "STORE.md is empty; leave it out instead")
    return text.encode("utf-8")


def semver_key(version: str):
    """A version as something that sorts the way versions do: numerically
    by part, and a pre-release before its release. Only for versions
    `SEMVER_RE` accepted."""
    major, minor, patch, pre = SEMVER_RE.match(version).groups()
    tail = (1,) if pre is None else (0, *((0, int(p)) if p.isdigit() else (1, p) for p in pre.split(".")))
    return (int(major), int(minor), int(patch), tail)


def parse_changelog(text: str) -> list:
    """`CHANGELOG.md` as `[{version, date, notes}]`, newest first, each
    `notes` the section's markdown between its heading and the next.
    What sits above the first `##` (a title, a preface) and an Unreleased
    section are not releases and are left out. Raises ValueError with a
    sentence naming the line, for `changelog_of` to report."""
    releases = []
    current = None
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        if not line.startswith("## ") and line.rstrip() != "##":
            if current is not None:
                current["lines"].append(line)
            continue
        if UNRELEASED_HEADING_RE.match(line):
            current = {"lines": []}  # read and dropped
            continue
        heading = VERSION_HEADING_RE.match(line)
        if not heading:
            raise ValueError(f"line {number}: {line.strip()!r} is not a version heading (`## 1.2.0`) or `## Unreleased`")
        version, date = heading["version"], heading["date"] or ""
        if not SEMVER_RE.match(version):
            raise ValueError(f"line {number}: {version!r} is not a version like 1.2.0")
        if date and not DATE_RE.match(date):
            raise ValueError(f"line {number}: {date!r} is not a date like 2026-09-30")
        current = {"version": version, "date": date, "lines": [], "line": number}
        releases.append(current)
    if not releases:
        raise ValueError("it has no `## <version>` section")
    out = []
    for release in releases:
        notes = "\n".join(release["lines"]).strip("\n").rstrip()
        where = f"line {release['line']}: {release['version']}"
        if not notes.strip():
            raise ValueError(f"{where} has no notes under it")
        if len(notes.encode("utf-8")) > MAX_CHANGE_NOTES:
            raise ValueError(f"{where} is {len(notes.encode('utf-8'))} bytes; a version's notes are at most {MAX_CHANGE_NOTES}")
        if out and semver_key(release["version"]) >= semver_key(out[-1]["version"]):
            raise ValueError(f"{where} is not older than {out[-1]['version']} above it; newest goes first, each once")
        out.append({"version": release["version"], "date": release["date"], "notes": notes})
    return out


def changelog_of(entry_id: str, crate: Path, version: str) -> list:
    """`CHANGELOG.md` from the reviewed crate, required, parsed, and with
    its newest section for the version the manifest ships."""
    text = store_text(entry_id, crate / "CHANGELOG.md", MAX_CHANGELOG_SOURCE)
    if text is None:
        fail(entry_id, "no CHANGELOG.md beside the manifest; every release needs a `## <version>` section there (README: Release notes)")
    try:
        releases = parse_changelog(text)
    except ValueError as why:
        fail(entry_id, f"CHANGELOG.md: {why}")
    if releases[0]["version"] != version:
        fail(entry_id, f"CHANGELOG.md's newest section is {releases[0]['version']}, the manifest ships {version}; "
                       "add the notes for this version on top (`python3 scripts/changelog.py draft <id>` starts one)")
    return releases


def versions_of(entry_id: str, entry: dict, crate: Path, version: str):
    """Every other place the extension's version is written, held to the
    manifest's: the crate's `version` in Cargo.toml — inherited from a
    workspace too — its own row in a committed Cargo.lock, and `version` in
    web/package.json for an entry whose front end the store builds.

    The manifest's number is the one that counts — it names the package,
    and Lumi's update check and review sheet read it — but cargo and pnpm
    name the same build by theirs, and nothing compared them: the sample's
    Cargo.toml said 0.1.0 through sixteen releases. One build, one number,
    told in the pull request. All of them are read as data; nothing runs."""
    problems = []

    top = (ROOT / entry["path"]).resolve()
    if not (crate / "Cargo.toml").is_file():
        fail(entry_id, f"no Cargo.toml at {crate / 'Cargo.toml'}")
    with open(crate / "Cargo.toml", "rb") as f:
        cargo = tomllib.load(f)
    package = cargo.get("package", {})
    name = package.get("name", "")
    # The workspace this crate is in: the nearest Cargo.toml above it with a
    # [workspace] table, as cargo finds it, but never past the entry's own
    # checkout. Cargo's members/exclude are not consulted — a crate a
    # workspace above it excludes would be read as a member here.
    workspace_dir, workspace = (crate, cargo) if "workspace" in cargo else (None, None)
    for parent in crate.parents:
        if workspace is not None or not parent.is_relative_to(top):
            break
        candidate = parent / "Cargo.toml"
        if candidate.is_file():
            with open(candidate, "rb") as f:
                found = tomllib.load(f)
            if "workspace" in found:
                workspace_dir, workspace = parent, found
    stated = package.get("version")
    if isinstance(stated, dict) and stated.get("workspace") is True:
        stated = (workspace or {}).get("workspace", {}).get("package", {}).get("version")
    if not isinstance(stated, str):
        problems.append(f'Cargo.toml gives the crate no version; write version = "{version}"')
    elif stated != version:
        problems.append(f"Cargo.toml says {stated}")

    lock_path = (workspace_dir or crate) / "Cargo.lock"
    if name and lock_path.is_file():
        with open(lock_path, "rb") as f:
            rows = tomllib.load(f).get("package", [])
        # The crate's own row: a path package, so no `source`. One from a
        # registry or git with the same name is somebody else's crate.
        locked = next((r.get("version") for r in rows if r.get("name") == name and "source" not in r), None)
        if locked is not None and locked != version:
            problems.append(
                f"{lock_path.relative_to(top)} has {name} at {locked} "
                f"(run `cargo update -p {name} --offline` beside it)"
            )

    web = entry.get("web")
    if isinstance(web, str):
        manifest_json = (crate / web / "package.json").resolve()
        # build_web refuses a `web` outside the crate with its own sentence.
        if manifest_json.is_relative_to(crate) and manifest_json.is_file():
            with open(manifest_json, "rb") as f:
                said = json.load(f).get("version")
            if not isinstance(said, str):
                problems.append(f'{web}/package.json gives no version; write "version": "{version}"')
            elif said != version:
                problems.append(f"{web}/package.json says {said}")

    if problems:
        fail(entry_id, f"the manifest ships {version}, but " + "; ".join(problems)
                       + " — every place that names the version names the manifest's")


def discussion_of(entry_id: str):
    """`{number, url}` of the entry's GitHub Discussion, from the
    DISCUSSIONS variable `discussions.py` fills in CI, or None — on a
    laptop, in a check, or when that job failed. Lumi hides the hearts
    for None rather than show a zero it cannot know."""
    listed = json.loads(os.environ.get("DISCUSSIONS") or "{}")
    return listed.get(entry_id)


# Where an entry kept in this repository is read on GitHub, for the store
# page's Source row. Written out rather than read from the git remote, which
# a fork's CI would name instead; the homepage's lib/extensions.ts accepts
# links under its own copy of it and no other.
STORE_SOURCE = "https://github.com/thiennguyen93/lumi-store/tree/main/"


def submodule_paths() -> set:
    """The paths .gitmodules pins, each an entry kept in a repository of
    its own rather than in this one."""
    gitmodules = ROOT / ".gitmodules"
    if not gitmodules.is_file():
        return set()
    found = (re.match(r"\s*path\s*=\s*(.+?)\s*$", line) for line in gitmodules.read_text(encoding="utf-8").splitlines())
    return {match.group(1).strip("/") for match in found if match}


def source_of(entry: dict):
    """The store page's link to an entry's source, or None for no Source
    row. An entry kept in this repository is read here, at the path the
    listing names. A private entry has no public source to name, and a
    submodule's is in its own repository at its pinned commit, which this
    does not name yet."""
    if entry.get("private") or entry["path"].strip("/") in submodule_paths():
        return None
    path = Path(entry["path"]) / entry.get("subdir", ".")
    return f"{STORE_SOURCE}{path.as_posix().strip('/')}/"


def notes_sha256(notes: str) -> str:
    """What a summary is pinned to: a version's notes, byte for byte. An
    edited section leaves its old summary unshown until it is redone."""
    return hashlib.sha256(notes.encode("utf-8")).hexdigest()


def check_summary(summary) -> list:
    """What is wrong with one version's summary envelope, as sentences;
    empty when nothing is."""
    if not isinstance(summary, dict) or summary.get("lumi_notes") != SUMMARY_ENVELOPE:
        return [f"summary is not a lumi_notes {SUMMARY_ENVELOPE} envelope"]
    locales = summary.get("locales")
    if not isinstance(locales, dict) or set(summary) != {"lumi_notes", "locales"}:
        return ["summary holds lumi_notes and locales, nothing else"]
    problems = []
    if sorted(locales) != sorted(SUMMARY_LOCALES):
        problems.append(f"summary locales are {sorted(locales)}; the store writes {SUMMARY_LOCALES}")
    for locale in SUMMARY_LOCALES:
        entry = locales.get(locale)
        if not isinstance(entry, dict) or set(entry) != {"headline", "items"}:
            problems.append(f"{locale}: holds a headline and items, nothing else")
            continue
        headline, items = entry["headline"], entry["items"]
        fields = [("headline", headline, MAX_SUMMARY_HEADLINE)]
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_SUMMARY_ITEMS:
            problems.append(f"{locale}: items is a list of 1 to {MAX_SUMMARY_ITEMS}")
        else:
            fields += [(f"item {n}", item, MAX_SUMMARY_ITEM) for n, item in enumerate(items, 1)]
        for what, value, most in fields:
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{locale}: {what} is empty")
                continue
            if len(value) > most:
                problems.append(f"{locale}: {what} is {len(value)} characters; at most {most}")
            for pattern, kind in SUMMARY_NOT_PLAIN:
                if pattern.search(value):
                    problems.append(f"{locale}: {what} has {kind} in it; plain sentences only")
    return problems


def summaries_of(entry_id: str, releases: list) -> dict:
    """`release-notes/<id>.json`: `{version: {notesSha256, summary}}`, or
    an empty map before the first one is written. The store's own file,
    but edited by hand in review, so held to its shape here — and to
    versions the changelog still has, so it cannot collect strays."""
    text = store_text(entry_id, RELEASE_NOTES_DIR / f"{entry_id}.json", MAX_RELEASE_NOTES)
    if text is None:
        return {}
    try:
        stored = json.loads(text)
    except json.JSONDecodeError as why:
        fail(entry_id, f"release-notes/{entry_id}.json is not JSON: {why}")
    if not isinstance(stored, dict):
        fail(entry_id, f"release-notes/{entry_id}.json maps versions to summaries")
    for version, one in stored.items():
        where = f"release-notes/{entry_id}.json: {version}"
        if version not in {release["version"] for release in releases}:
            fail(entry_id, f"{where} is not a version in CHANGELOG.md")
        if not isinstance(one, dict) or set(one) != {"notesSha256", "summary"}:
            fail(entry_id, f"{where} holds notesSha256 and summary, nothing else")
        if not re.fullmatch(r"[0-9a-f]{64}", str(one["notesSha256"])):
            fail(entry_id, f"{where}: notesSha256 is a sha256 in hex")
        problems = check_summary(one["summary"])
        if problems:
            fail(entry_id, f"{where}: " + "; ".join(problems))
    return stored


def release_rows(releases: list, summaries: dict) -> list:
    """Each release with the hash of its notes and the store's summary
    when it was written for exactly those notes — `null` otherwise, and
    readers show the notes. One rule for `changes_json` and
    `history_json`, so the two files never disagree about a release they
    both hold."""
    out = []
    for release in releases:
        sha = notes_sha256(release["notes"])
        stored = summaries.get(release["version"])
        summary = stored["summary"] if stored and stored["notesSha256"] == sha else None
        out.append({**release, "notesSha256": sha, "summary": summary})
    return out


def encode_rows(rows: list) -> bytes:
    """Same bytes for the same rows, so a content-hashed name only moves
    when something in them does."""
    return (json.dumps(rows, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def changes_json(releases: list, summaries: dict) -> bytes:
    """The history Lumi reads: the newest releases that fit, at most
    MAX_CHANGES_VERSIONS and MAX_CHANGES bytes. The ceiling is not ours to
    raise — a shipped Lumi refuses a file over 48 KB and its store page
    then shows no release notes at all — so the whole history goes out
    beside it as `history_json`."""
    out = release_rows(releases[:MAX_CHANGES_VERSIONS], summaries)
    # Oldest dropped first; the newest always stays (it is at most
    # MAX_CHANGE_NOTES plus a summary, well under the ceiling).
    while len(out) > 1 and len(encode_rows(out)) > MAX_CHANGES:
        out.pop()
    return encode_rows(out)


def history_json(releases: list, summaries: dict) -> bytes:
    """Every release `CHANGELOG.md` holds, `changes_json`'s rows untrimmed,
    for lumikeys.app's What's new, which lists a version a line and opens
    one on a press. Bounded by the source (MAX_CHANGELOG_SOURCE, each
    version's notes at most MAX_CHANGE_NOTES) and by the summaries, which
    are short; nothing in Lumi reads it."""
    return encode_rows(release_rows(releases, summaries))


def check_ui(entry_id: str, manifest: dict, ui_dir: Path):
    """Windows and pages have to point at files that ship — the same
    cross-check Lumi's installer runs at the stage, made here first. Run
    against the tree that is packed, so for a web entry that is the build's
    output, not the (absent) ui/ in the source."""
    for window in manifest.get("window", []):
        declared = window.get("path", "") or "index.html"
        if not (ui_dir / declared).is_file():
            fail(entry_id, f"window {window.get('name')} points at ui/{declared}, which does not exist")
    for noun, declared in declared_pages(entry_id, manifest):
        if not (ui_dir / declared).is_file():
            fail(entry_id, f"the {noun} points at ui/{declared}, which does not exist")
    for command in manifest.get("command", []):
        # Not `icon`: that name is the package's icon.svg, returned below.
        mark = str(command.get("icon", "")).strip()
        if mark.endswith(".svg"):
            mark_path = ui_dir / mark
            if not mark_path.is_file():
                fail(entry_id, f"the command {command.get('name')} draws its icon from ui/{mark}, which does not exist")
            # The installer's own ceiling for a command mark, icon.svg's.
            if mark_path.stat().st_size > MAX_ICON:
                fail(entry_id, f"the command {command.get('name')}'s icon ui/{mark} is past {MAX_ICON} bytes")
    # The extension's app in Applications (Lumi 1.89), by the installer's same
    # two rules: its `[launcher] icon` ships, and is no bigger than icon.svg
    # may be. Lumi draws it into the app. Joined only once it is a plain path
    # under ui/, the rule `check_launcher` already refused anything else by.
    launcher = manifest.get("launcher")
    if "launcher" in manifest.get("extension", {}).get("capabilities", []) and isinstance(launcher, dict):
        drawn = rust_trim(str(launcher.get("icon", "")))
        if drawn.endswith(".svg") and is_valid_ui_path(drawn):
            drawn_path = ui_dir / drawn
            if not drawn_path.is_file():
                fail(entry_id, f"[launcher] icon draws the app from {drawn}, and the package ships no ui/{drawn} file")
            if drawn_path.stat().st_size > MAX_ICON:
                fail(entry_id, f"[launcher] icon ui/{drawn} is past {MAX_ICON} bytes")
    ui_members(entry_id, ui_dir)


def ui_of(entry_id: str, entry: dict, crate: Path, manifest: dict) -> Path:
    """The ui/ tree to pack when this process builds: the web build's
    output for a web entry, the reviewed ui/ otherwise. Checked either way."""
    ui_dir = build_web(entry_id, crate, entry) if entry.get("web") else crate / "ui"
    check_ui(entry_id, manifest, ui_dir)
    return ui_dir


def built_ui(entry_id: str, entry: dict, crate: Path, manifest: dict, built: Path) -> Path:
    """`--sign-built`'s ui/: from the build job for a web entry — held to
    the same checks as any ui/ — and from the reviewed source otherwise,
    in which case whatever a build job left beside the wasm is ignored."""
    if not entry.get("web"):
        ui_dir = crate / "ui"
    else:
        ui_dir = built / f"wasm-{entry_id}" / "ui"
        if not ui_dir.is_dir() or ui_dir.is_symlink():
            fail(entry_id, f"the build handed over no ui/ at {ui_dir}")
    check_ui(entry_id, manifest, ui_dir)
    return ui_dir


def built_wasm(entry_id: str, built: Path) -> Path:
    """The one file the signing half takes from a build job, held to the
    two things that can be known about it without trusting the build: it
    is no bigger than the installer takes, and it is a component."""
    wasm = built / f"wasm-{entry_id}" / "extension.wasm"
    if not wasm.is_file() or wasm.is_symlink():
        fail(entry_id, f"the build handed over no extension.wasm at {wasm}")
    size = wasm.stat().st_size
    if size > MAX_WASM:
        fail(entry_id, f"extension.wasm is {size} bytes; the installer caps it at {MAX_WASM}")
    with open(wasm, "rb") as f:
        if f.read(len(COMPONENT_HEADER)) != COMPONENT_HEADER:
            fail(entry_id, "extension.wasm is not a WebAssembly component")
    return wasm


def build_one(entry_id: str, out: Path):
    """`--build`: the untrusted half, for one entry. Validates the source
    first so a bad manifest fails here, in the pull request's own terms,
    rather than after a build."""
    entry = next((e for e in listed_entries() if e["id"] == entry_id), None)
    if entry is None:
        sys.exit(f"error: {entry_id} is not in extensions.toml")
    require_fetched(entry)
    crate, _, manifest, _, _ = sources(entry)
    wasm = build_wasm(entry_id, crate, bool(entry.get("private")))
    out.mkdir(parents=True, exist_ok=True)
    (out / "extension.wasm").write_bytes(wasm.read_bytes())
    if entry.get("web"):
        copy_tree(entry_id, ui_of(entry_id, entry, crate, manifest), out / "ui")
    print(f"built {entry_id} into {out}")


def main(check: bool = False, built: "Path | None" = None):
    listed = listed_entries()
    DIST.mkdir(parents=True, exist_ok=True)
    served = serving()
    slots = media_slots()
    # Media for an extension the store does not list is a typo in a folder
    # name, not something to carry silently.
    listed_ids = {one["id"] for one in listed}
    for folder in sorted(media_dir().iterdir()) if media_dir().is_dir() else []:
        if folder.name != "slots.json" and folder.name not in listed_ids:
            sys.exit(f"error: store-media/{folder.name}: no listed extension has that id")
    index = []
    for entry in listed:
        entry_id = entry["id"]
        if check and entry.get("private") and not fetched(entry):
            print(f"{entry_id}: skipped — private source not available (no deploy key, as on a fork's pull request)")
            continue
        require_fetched(entry)
        crate, manifest_path, manifest, ext, icon = sources(entry)
        # Before anything is built: a missing or out-of-step changelog is
        # the cheapest thing to tell a PR about.
        releases = changelog_of(entry_id, crate, ext["version"])
        versions_of(entry_id, entry, crate, ext["version"])
        # A link that is not one video is refused before the build, with
        # the changelog, for the same reason; its picture is fetched with
        # the screenshots, below.
        video = video_of(entry_id, ext)
        # The hero's media too: checked here, published with the pictures.
        media = media_of(entry_id, slots)
        summaries = summaries_of(entry_id, releases)
        made_from = sources_sha256(entry_id, crate, ext)
        kept = carried(entry_id, ext["version"], made_from, served.get(entry_id))
        package_name = f"{entry_id}-{ext['version']}.tar.gz"
        package_path = DIST / package_name
        if kept is not None and not check:
            # The bytes it went out as, and the signature made over them.
            package = kept.read_bytes()
            package_path.write_bytes(package)
            Path(f"{package_path}.sig").write_bytes(Path(f"{kept}.sig").read_bytes())
        else:
            # From a build job when the halves are split, built here when
            # they are not — and in both cases the manifest and icon are
            # packed from the reviewed source by this process. A check
            # still builds and packs a carried version: it is how the pull
            # request learns its source still builds.
            if built is None:
                wasm = build_wasm(entry_id, crate, bool(entry.get("private")))
                ui_dir = ui_of(entry_id, entry, crate, manifest)
            else:
                wasm = built_wasm(entry_id, built)
                ui_dir = built_ui(entry_id, entry, crate, manifest, built)
            package = pack(entry_id, manifest_path, wasm, icon, ui_dir, strip_comments=bool(entry.get("private")))
            package_path.write_bytes(package)
            # A check has no key to sign with, by design: the job a pull
            # request runs is the one a submission's build script runs in.
            if not check:
                sign(entry_id, package_path)

        # The pictures, the page's text and the icon, beside the package,
        # each named by its content rather than the version: they change
        # without a bump, and what serves them caches a file for a year, so
        # a changed one needs a new name of its own.
        shot_urls = [
            published(entry_id, shot.read_bytes(), kind)
            for shot, kind in screenshots_of(entry_id, crate, ext)
        ]
        poster_url = published(entry_id, video_poster(entry_id, video), "jpg") if video else ""
        media_urls = {
            slot: {kind: published(entry_id, data, ext) for kind, (data, ext) in found.items()}
            for slot, found in media.items()
        }
        details = details_of(entry_id, crate)
        details_url = published(entry_id, details, "md") if details is not None else ""
        icon_url = published(entry_id, icon.read_bytes(), "svg") if icon is not None else ""
        changelog_url = published(entry_id, changes_json(releases, summaries), "json")
        history_url = published(entry_id, history_json(releases, summaries), "json")
        if check:
            newest = releases[0]
            summarized = summaries.get(newest["version"], {}).get("notesSha256") == notes_sha256(newest["notes"])
            print(f"{entry_id} {newest['version']}: what's new, as published —")
            for line in newest["notes"].splitlines()[:12]:
                print(f"    {line}")
            print(f"    (summary: {'yes' if summarized else 'pending — proposed after merge'})")
            if kept is not None:
                print(f"    (package: {newest['version']} is already published; the store keeps serving it)")
        # Same two spellings the host's own manifest reader accepts
        # (`min-lumi-version`, aliased from `min_lumi_version`) — mirrored
        # into the index so Lumi's update check can word a recommendation
        # without downloading the package first. Browse copy, same trust
        # level as every other field here: the real floor is still enforced
        # by the host against the *verified* package's own manifest at
        # install time, never by this string.
        min_lumi_version = (
            ext.get("min-lumi-version") or ext.get("min_lumi_version") or ""
        ).strip()
        index.append(
            {
                "id": entry_id,
                "name": ext["name"],
                "version": ext["version"],
                "minLumiVersion": min_lumi_version,
                "description": ext.get("description", ""),
                "author": ext.get("author", ""),
                "capabilities": ext.get("capabilities", []),
                # Window titles, for the page and any future surface: the
                # one contribution that draws arbitrary content deserves a
                # line on the shelf too. Lumi ignores this field — the app
                # reads windows out of the verified package's manifest. A
                # window declared `listed = false`, or with copies, is the
                # extension's to open and has no button in Lumi, so it is not
                # on the shelf either; the review sheet, which reads the
                # package, lists it.
                "windows": [
                    w.get("title") or w.get("name", "")
                    for w in manifest.get("window", [])
                    if w.get("listed", True) is not False and "copies" not in w
                ],
                "icon": icon_url,
                # The Extension Store's shelf copy. The store's own words
                # (category, featured, beta, from extensions.toml) and the
                # author's (screenshots, and what the manifest adds), for a
                # page drawn before anything is downloaded. Browse copy like
                # the rest: the review sheet reads the verified package.
                # A Lumi from before `beta` ignores it and draws no tag.
                "category": entry["category"],
                "featured": entry.get("featured", False),
                "beta": entry.get("beta", False),
                "screenshots": shot_urls,
                # `{youtube, poster}` or null: the demo video, as the id
                # `video_of` read out of the author's link and the picture
                # `video_poster` published beside the package. Its own
                # field rather than a row of `screenshots`, which a Lumi
                # from before it downloads as a picture and would refuse.
                "video": {"youtube": video, "poster": poster_url} if video else None,
                # The featured hero's media, by slot: `{slot: {cover,
                # preview?, focus?}}` as URLs — store-owned, from
                # store-media/<id>/, checked against store-media/slots.json.
                # A Lumi from before it ignores the field; a Lumi asks only
                # for the slots its UI kit draws.
                "media": media_urls,
                "details": details_url,
                # The release history: `[{version, date, notes, notesSha256,
                # summary}]`, newest first — the author's CHANGELOG.md
                # sections, and the store's short en/vi summary of each
                # (`release-notes/<id>.json`, or null while none matches
                # the notes). Named by its content, like `details`. The
                # newest MAX_CHANGES_VERSIONS that fit in MAX_CHANGES bytes,
                # since Lumi downloads it on a page open.
                "changelog": changelog_url,
                # The same rows for every release, untrimmed — lumikeys.app's
                # What's new. Lumi ignores it (its store rows are not
                # deny_unknown_fields), so a file of any length here never
                # reaches the app's 48 KB refusal.
                "history": history_url,
                # `{number, url}` or null: the entry's thread in the repo's
                # Extensions discussions (`discussions.py`). Lumi reads
                # the hearts on it live from GitHub — the index says which
                # thread, never how many, since a count here is stale the
                # moment it is written.
                "discussion": discussion_of(entry_id),
                # Where the source is read (`source_of`), or null for an
                # entry whose source is not in this repository. The store
                # page's Source row; Lumi ignores it.
                "source": source_of(entry),
                "size": len(package),
                "commands": [c.get("label") or c.get("name", "") for c in manifest.get("command", [])],
                "shortcuts": [
                    {
                        "command": s.get("command", ""),
                        "label": next(
                            (c.get("label") or c.get("name", "")
                             for c in manifest.get("command", [])
                             if c.get("name") == s.get("command")),
                            s.get("command", ""),
                        ),
                        "key": s.get("key", ""),
                    }
                    for s in manifest.get("shortcut", [])
                ],
                "pages": [p.get("label") or p.get("name", "") for p in manifest.get("page", [])],
                "package": f"{BASE_URL}/{package_name}",
                "signature": f"{BASE_URL}/{package_name}.sig",
                # Extra context the app tolerates and future surfaces can
                # use; Lumi tolerates unknown index fields by design.
                "sha256": hashlib.sha256(package).hexdigest(),
                # What the package was made from (`sources_sha256`): the
                # next run carries this version only while it still is.
                "sourcesSha256": made_from,
            }
        )

    if check:
        # Rendered and dropped: an index naming signatures that were never
        # made is not something to leave lying in dist/ for a later push.
        page(index)
        print(f"checked {len(index)} extension(s): valid, built and packed; nothing signed")
        return

    (DIST / "index.json").write_text(json.dumps(index, indent=2) + "\n")
    (DIST / "categories.json").write_text(categories_json())
    (DIST / "index.html").write_text(page(index))
    # The site root: /lumi-store/ answered 404 while everything lived one
    # directory down, which reads as the whole store being broken. One
    # kind of thing per path segment — /extensions/ today, /templates/
    # later — and the root points at the shelf people mean.
    (DIST.parent / "index.html").write_text(
        '<!doctype html><meta charset="utf-8">'
        '<meta http-equiv="refresh" content="0; url=extensions/">'
        '<title>Lumi store</title>'
        '<a href="extensions/">Lumi extensions</a>\n'
    )
    print(f"published {len(index)} extension(s) to {DIST}")


def icon_img(entry: dict) -> str:
    """An <img>, never inline SVG: the icon came out of a submission, and
    an image context is where an SVG's scripts do not run."""
    url = entry.get("icon", "")
    if not url:
        return ""
    return (
        f'<img class="icon" src="{html.escape(url, quote=True)}"'
        ' alt="" width="28" height="28"> '
    )


def discussion_link(entry: dict) -> str:
    thread = entry.get("discussion")
    if not thread:
        return ""
    return f' <a class="discuss" href="{html.escape(thread["url"], quote=True)}">❤️ Like or discuss</a>'


def page(index: list) -> str:
    """The store's web face: the same index, browsable, with Install
    buttons that open `lumi://extensions/install?id=<id>`.

    The link carries the id and nothing else — Lumi resolves it against
    this same index over https and requires the store signature, so the
    page (and any page copying its links) can start an install *review*,
    never an install. Every string here came out of a reviewed manifest,
    and is HTML-escaped anyway: review is a wall against malice, not
    against an author's stray `<` breaking the shelf.
    """
    rows = "\n".join(
        f'''  <article>
    <h2>{icon_img(e)}{html.escape(e["name"])} <small>{html.escape(e["version"])}</small></h2>
    <p class="by">{html.escape(e["author"])}</p>
    <p>{html.escape(e["description"])}</p>
    <p class="caps">{html.escape(", ".join(e["capabilities"]) or "reaches nothing outside Lumi")}</p>
    <p><a class="install" href="lumi://extensions/install?id={html.escape(e["id"], quote=True)}">Install in Lumi</a>{discussion_link(e)}</p>
  </article>'''
        for e in index
    )
    if not rows:
        rows = "  <p>Nothing is listed yet.</p>"
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lumi extensions</title>
<style>
  :root {{ color-scheme: light dark; font-family: -apple-system, system-ui, sans-serif; }}
  body {{ max-width: 640px; margin: 3rem auto; padding: 0 16px; line-height: 1.5; }}
  article {{ border-top: 1px solid color-mix(in srgb, currentColor 15%, transparent); padding: 1rem 0; }}
  small, .by, .caps {{ opacity: .65; }}
  .caps {{ font-size: .85em; }}
  .install {{ display: inline-block; padding: .4em 1em; border: 1px solid currentColor; border-radius: 8px; text-decoration: none; }}
  .discuss {{ margin-left: .75em; }}
</style>
<h1>Lumi extensions</h1>
<p>Install opens Lumi, which downloads the package, verifies the store
signature, and shows what the extension may reach before anything lands.
No Lumi yet? <a href="https://lumikeys.app">Get it first.</a></p>
{rows}
</html>
"""


USAGE = "usage: publish.py [--check | --list | --path ID | --build ID OUT | --sign-built DIR]"

if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        main()
    elif args == ["--check"]:
        main(check=True)
    elif args == ["--list"]:
        # Two lines for $GITHUB_OUTPUT: the build matrix, and which of its
        # entries need scripts/fetch-private.sh first.
        listed = listed_entries()
        print("entries=" + json.dumps([e["id"] for e in listed]))
        print("private=" + json.dumps([e["id"] for e in listed if e.get("private")]))
    elif len(args) == 2 and args[0] == "--path":
        entry = next((e for e in listed_entries() if e["id"] == args[1]), None)
        if entry is None:
            sys.exit(f"error: {args[1]} is not in extensions.toml")
        print(entry["path"])
    elif len(args) == 3 and args[0] == "--build":
        build_one(args[1], Path(args[2]))
    elif len(args) == 2 and args[0] == "--sign-built":
        main(built=Path(args[1]))
    else:
        sys.exit(f"error: {' '.join(args)!r} — {USAGE}")
