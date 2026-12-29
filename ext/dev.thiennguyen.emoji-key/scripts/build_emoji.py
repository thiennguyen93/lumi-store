#!/usr/bin/env python3
"""Write ui/emoji.js: every emoji with its English and Vietnamese words.

    npm pack emojibase-data@18.0.0 cldr-annotations-full@49.1.0 \\
        cldr-annotations-derived-full@49.1.0
    # unpack each into a directory of its own, then
    python3 scripts/build_emoji.py <emojibase> <annotations> <derived>

Each argument is an unpacked `package` directory. English names, groups,
order and skin tones are emojibase's; Vietnamese is CLDR's.
"""
import json
import pathlib
import sys

# macOS draws a new emoji a few months after Unicode names it.
NEWEST = 16
COMPONENT = 2  # skin tones and hair, which are not emoji on their own
OUT = pathlib.Path(__file__).resolve().parent.parent / "ui" / "emoji.js"
HEAD = """// Written by scripts/build_emoji.py; change that, not this.
// From emojibase-data (MIT) and Unicode CLDR (Unicode-3.0): THIRD-PARTY-NOTICES.md.
//
// One line each: emoji, English name, Vietnamese name, other words for it,
// group, the five skin tones light to dark, and the Emoji version.
export const EMOJI = [
"""


def bare(emoji):
    return emoji.replace("\ufe0f", "")


def tones(entry):
    found = {}
    for skin in entry.get("skins", []):
        tone = skin["tone"] if isinstance(skin["tone"], list) else [skin["tone"]]
        if len(set(tone)) == 1:
            found[tone[0]] = skin["emoji"]
    return [found[tone] for tone in range(1, 6)] if len(found) == 5 else []


def main(emojibase, *annotations):
    vietnamese = {}
    for package in annotations:
        for path in pathlib.Path(package).glob("annotations*/vi/annotations.json"):
            [body] = json.loads(path.read_text("utf-8")).values()
            vietnamese.update({bare(key): value for key, value in body["annotations"].items()})
    entries = json.loads((pathlib.Path(emojibase) / "en" / "data.json").read_text("utf-8"))
    lines = []
    for entry in sorted(entries, key=lambda entry: entry.get("order") or 0):
        if entry.get("group") in (None, COMPONENT) or entry["version"] > NEWEST:
            continue
        said = vietnamese.get(bare(entry["emoji"]), {})
        names = [entry["label"], said.get("tts", [entry["label"]])[0]]
        words = dict.fromkeys(said.get("default", []) + entry.get("tags", []))
        row = [entry["emoji"], *names, "|".join(word for word in words if word not in names), entry["group"], tones(entry), entry["version"]]
        lines.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    OUT.write_text(HEAD + ",\n".join(lines) + ",\n];\n", "utf-8")
    print(f"{len(lines)} emoji, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
