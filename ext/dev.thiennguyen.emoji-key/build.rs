//! The search index, from the panel's own word lists: `ui/emoji.js` and
//! `ui/words.js`, each list one JSON array a line. Made here rather than at
//! run time because a word typed in an app has about 25 milliseconds for all
//! of it, in an instance that begins empty.

use std::fmt::Write as _;
use std::{env, fs, path::Path};

#[path = "src/letters.rs"]
#[allow(dead_code)]
mod letters;

use letters::{face, fold, squash};

type Emoji = (String, String, String, String, u8, Vec<String>, f32);

fn lines<T: serde::de::DeserializeOwned>(text: &str) -> Vec<T> {
    text.lines().filter_map(|line| serde_json::from_str(line.trim().trim_end_matches(',')).ok()).collect()
}

fn bare(emoji: &str) -> String {
    emoji.replace('\u{fe0f}', "")
}

fn main() {
    for watched in ["ui/emoji.js", "ui/words.js", "src/letters.rs", "build.rs"] {
        println!("cargo:rerun-if-changed={watched}");
    }
    let emoji: Vec<Emoji> = lines(&fs::read_to_string("ui/emoji.js").expect("ui/emoji.js"));
    assert!(emoji.len() > 1800, "read only {} emoji", emoji.len());
    let words = fs::read_to_string("ui/words.js").expect("ui/words.js");
    let chat: Vec<(String, String)> = lines(&words);
    let faces: Vec<(String, String)> = lines(words.split("export const FACES").nth(1).expect("the faces"));
    assert!(faces.len() > 30, "read only {} lines of faces", faces.len());
    assert!(chat.len() > 100, "read only {} lines of chat words", chat.len());

    let mut out = String::from("pub static EMOJI: &[Emoji] = &[\n");
    for (each, en, vi, _, _, tones, version) in &emoji {
        writeln!(out, "Emoji {{ emoji: {each:?}, en: {en:?}, vi: {vi:?}, tones: &{tones:?}, version: {version:?} }},").unwrap();
    }
    out.push_str("];\npub static WORDS: &[Word] = &[\n");
    let mut line = |folded: String, said: String, at: usize, kind: &str| {
        writeln!(out, "Word {{ folded: {folded:?}, said: {said:?}, at: {at}, kind: Kind::{kind} }},").unwrap();
    };
    for (at, (_, en, vi, more, group, ..)) in emoji.iter().enumerate() {
        // A flag is "flag: Vietnam"; its country is a name for it too.
        let country = [vi, en].into_iter().filter(|_| *group == 9).filter_map(|name| name.split(": ").nth(1));
        let mut seen: Vec<String> = Vec::new();
        for (word, kind) in [vi.as_str(), en.as_str()].into_iter().chain(country).map(|name| (name, "Name")).chain(more.split('|').map(|word| (word, "Word"))) {
            let said = word.to_lowercase();
            if said.is_empty() || seen.contains(&said) {
                continue;
            }
            line(fold(&said), said.clone(), at, kind);
            seen.push(said);
        }
    }
    // Each emoji of a line, in its order; matched to the list's without the
    // variation selector, longest first so a joined one is not its parts.
    let mut by_length: Vec<(String, usize)> = emoji.iter().enumerate().map(|(at, one)| (bare(&one.0), at)).collect();
    by_length.sort_by_key(|(text, _)| std::cmp::Reverse(text.len()));
    let each_of = |shown: &str| {
        let shown = bare(shown);
        let (mut rest, mut found) = (shown.as_str(), Vec::new());
        while !rest.is_empty() {
            let (text, at) = by_length.iter().find(|(text, _)| rest.starts_with(text.as_str())).unwrap_or_else(|| panic!("{shown}: {rest}"));
            found.push(*at);
            rest = &rest[text.len()..];
        }
        found
    };
    for (words, shown) in &chat {
        let found = each_of(shown);
        for word in words.split(", ").map(str::to_lowercase) {
            // The faces have a list of their own, below.
            if !word.chars().all(|c| c.is_alphanumeric() || c == '_' || c == ' ') {
                continue;
            }
            let apart = |text: &str| text.split(' ').map(squash).collect::<Vec<_>>().join(" ");
            // A phrase keeps its letters; one word is as it is meant.
            let kept = |text: String| if text.contains(' ') { text } else { apart(&text) };
            for (rank, at) in found.iter().enumerate() {
                line(kept(fold(&word)), kept(word.clone()), *at, &format!("Chat({rank})"));
            }
        }
    }
    out.push_str("];\npub static FACES: &[(&str, &[u16])] = &[\n");
    for (words, shown) in &faces {
        let found = each_of(shown);
        for word in words.split(", ") {
            writeln!(out, "({:?}, &{found:?}),", face(word)).unwrap();
        }
    }
    out.push_str("];\n");
    fs::write(Path::new(&env::var("OUT_DIR").unwrap()).join("index.rs"), out).expect("the index");
}
