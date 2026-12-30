//! Emoji for a word typed in an app after `:`: one word, so nothing in it is a
//! space, and spelled as people spell in a hurry.
//!
//! In turn, each only when the one before found nothing that good: a word as
//! it is listed; names run together, `matcuoi`; a name with a word left out,
//! `traitimdo`; and a slip of the keys, `rokcet`, which is said to be a guess.
//! What each is worth follows ui/search.js, so the panel and this agree on
//! what comes first.

use crate::letters::{face, fold, squash};
use crate::telex::{telex, vni};

pub struct Emoji {
    pub emoji: &'static str,
    pub en: &'static str,
    pub vi: &'static str,
    /// The five skin tones, light to dark, or none.
    pub tones: &'static [&'static str],
    pub version: f32,
}

pub struct Word {
    /// Lower case, no accents.
    folded: &'static str,
    /// Lower case, as written.
    said: &'static str,
    at: u16,
    kind: Kind,
}

#[derive(Clone, Copy, PartialEq)]
enum Kind {
    Name,
    Word,
    /// A word people chat with, and the emoji's place in its line.
    Chat(u8),
}

include!(concat!(env!("OUT_DIR"), "/index.rs"));

/// What the person has set and uses.
#[derive(Default)]
pub struct Taste<'a> {
    /// The Vietnamese chat words.
    pub chat: bool,
    /// How much an emoji is used, 0 to 1.
    pub used: Vec<(&'a str, f64)>,
    /// What this macOS cannot draw.
    pub undrawn: Vec<&'a str>,
}

pub struct Found {
    pub emoji: Vec<&'static Emoji>,
    /// Nothing matched what was typed: these are what may have been meant.
    pub guess: bool,
}

/// A whole match of a chat word, and of a name: ui/search.js's.
const CHAT: f64 = 240.0;
const NAME: f64 = 100.0;

/// The emoji for `word`, best first. `raw` is the keys that made it, which say
/// more where an input method has changed an English word (`less` to `les`).
pub fn find(word: &str, raw: &str, taste: &Taste<'_>, most: usize) -> Found {
    let mut reads: Vec<String> = Vec::new();
    for read in [Some(word.to_lowercase()), Some(raw.to_lowercase()), telex(&raw.to_lowercase()), vni(&raw.to_lowercase())].into_iter().flatten() {
        let read = read.replace('_', "");
        if !read.is_empty() && !reads.contains(&read) {
            reads.push(read);
        }
    }
    let scored: Vec<Scores> = reads.iter().map(|read| score(read, taste)).collect();
    // The reading that is a word of its own leads: `chair` is a chair, though
    // Telex makes something of it, and `chiuj` is no word until it is read.
    let lead = scored.iter().position(|one| one.whole).or_else(|| scored.iter().position(|one| !one.of.is_empty()));
    let Some(lead) = lead else { return guesses(&reads, taste, most) };
    let mut all: Vec<(f64, u16)> = Vec::new();
    for (each, scores) in scored.iter().enumerate() {
        let behind = if each == lead { 0.0 } else { 1000.0 };
        for (worth, at) in &scores.of {
            all.push((worth - behind, *at));
        }
    }
    Found { emoji: best(all, taste, most), guess: false }
}

/// The emoji for what follows `trigger` in an app: a word, or a typed face.
///
/// **A face is read two ways.** The trigger only opens, so what follows it may
/// be a face of its own: `::)`, `:<3`. And the trigger may be the first mark
/// of one: `:)`, `;p`. A face that is all there comes before one only begun,
/// and before the words: `:d` is 😃, and `:dog` still a dog.
pub fn typed(trigger: &str, word: &str, raw: &str, taste: &Taste<'_>, most: usize) -> Found {
    let (whole, own) = (face(&format!("{trigger}{word}")), face(word));
    let mut found: Vec<u16> = faces(|listed| listed == whole);
    found.extend(faces(|listed| listed == own));
    let begun = |said: &str| faces(|listed| listed.len() > said.len() && listed.starts_with(said));
    let lettered = word.chars().all(|c| c.is_alphanumeric() || c == '_');
    // `:fire:` and `:thumbs-up`, as chat apps spell them.
    let plain = |text: &str| text.strip_suffix(':').unwrap_or(text).replace('-', "");
    let mut guess = false;
    let mut words = Vec::new();
    if lettered {
        let more = find(word, raw, taste, most);
        guess = more.guess && found.is_empty();
        if guess || !more.guess {
            words = more.emoji;
        }
    } else {
        let mut more = begun(&whole);
        if found.is_empty() && more.is_empty() {
            more = begun(&own);
        }
        found.extend(more);
        let said = plain(word);
        if found.is_empty() && !said.is_empty() && said.chars().all(|c| c.is_alphanumeric() || c == '_') {
            let more = find(&said, &plain(raw), taste, most);
            if !more.guess {
                words = more.emoji;
            }
        }
    }
    let mut emoji: Vec<&'static Emoji> = Vec::new();
    for one in found.into_iter().map(|at| &EMOJI[usize::from(at)]).chain(words) {
        if emoji.len() < most && !emoji.iter().any(|kept| kept.emoji == one.emoji) && !taste.undrawn.contains(&one.emoji) {
            emoji.push(one);
        }
    }
    Found { emoji, guess }
}

/// The emoji of every typed face that `is` one looked for, in their order.
fn faces(is: impl Fn(&str) -> bool) -> Vec<u16> {
    FACES.iter().filter(|(listed, _)| is(listed)).flat_map(|(_, emoji)| emoji.iter().copied()).collect()
}

struct Scores {
    of: Vec<(f64, u16)>,
    /// Something is called exactly this.
    whole: bool,
}

fn best(mut all: Vec<(f64, u16)>, taste: &Taste<'_>, most: usize) -> Vec<&'static Emoji> {
    all.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let mut kept: Vec<u16> = Vec::new();
    for (_, at) in all {
        let undrawn = || taste.undrawn.contains(&EMOJI[at as usize].emoji);
        if kept.len() < most && !kept.contains(&at) && !undrawn() {
            kept.push(at);
        }
    }
    kept.into_iter().map(|at| &EMOJI[at as usize]).collect()
}

fn score(read: &str, taste: &Taste<'_>) -> Scores {
    let folded = fold(read);
    let accented = (folded != read).then_some(read);
    let meant = squash(&folded);
    let used = |at: u16| taste.used.iter().find(|(emoji, _)| *emoji == EMOJI[at as usize].emoji).map_or(0.0, |(_, much)| *much);
    let mut scores = Scores { of: Vec::new(), whole: false };
    for word in WORDS {
        let chat = matches!(word.kind, Kind::Chat(_));
        if chat && !taste.chat {
            continue;
        }
        let how = met(word.folded, &folded).or_else(|| (chat && meant != folded && word.folded == meant).then_some(Met::Whole));
        let Some(how) = how else { continue };
        let same = accented.is_none_or(|accented| holds(word.said, accented) || holds(word.said, &squash(accented)));
        let worth = match (word.kind, how) {
            (Kind::Chat(rank), Met::Whole) if same => CHAT - 9.0 * f64::from(rank),
            (Kind::Chat(rank), Met::Whole) => 62.0 - 2.0 * f64::from(rank),
            (Kind::Chat(rank), Met::Words | Met::Begins) if same && folded.len() > 1 => 54.0 - 2.0 * f64::from(rank),
            (Kind::Chat(_), _) => continue,
            (kind, how) => {
                let name = kind == Kind::Name;
                let plain = match how {
                    Met::Whole => if name { NAME } else { 90.0 },
                    Met::Words => if name { 80.0 } else { 66.0 },
                    Met::Within => 60.0,
                    Met::Begins => if name { 56.0 } else { 52.0 },
                    Met::Skips => if name { 48.0 } else { 40.0 },
                    Met::WithinBegins => 44.0,
                };
                plain + if accented.is_none() { 0.0 } else if same { 30.0 } else { -30.0 }
            }
        };
        scores.whole |= how == Met::Whole && same;
        scores.of.push((worth + used(word.at) * if chat { 8.0 } else { 30.0 }, word.at));
    }
    scores
}

/// Whether `said`, its spaces aside, has `part` in it.
fn holds(said: &str, part: &str) -> bool {
    if !said.contains(' ') {
        return said.contains(part);
    }
    said.replace(' ', "").contains(part)
}

/// How a typed word meets a listed one.
#[derive(Clone, Copy, PartialEq, Debug)]
enum Met {
    /// All of it.
    Whole,
    /// Its first words, whole.
    Words,
    /// Words further in, whole.
    Within,
    /// Its beginning, partway through a word.
    Begins,
    /// Words of it in order, with others left out.
    Skips,
    /// The beginning of a word further in.
    WithinBegins,
}

/// Shorter than this, letters that run from one word into the next are more
/// likely another word.
const RUNS_ON: usize = 4;

fn met(listed: &str, typed: &str) -> Option<Met> {
    if typed.is_empty() {
        return None;
    }
    let mut within = None;
    let mut from = 0;
    loop {
        match runs(&listed[from..], typed) {
            Some((true, _)) if from == 0 => return Some(Met::Whole),
            Some((_, true)) if from == 0 => return Some(Met::Words),
            Some(_) if from == 0 => return Some(Met::Begins),
            Some((all, whole)) => {
                let this = if all || whole { Met::Within } else { Met::WithinBegins };
                if within != Some(Met::Within) {
                    within = Some(this);
                }
            }
            None => {}
        }
        match listed[from..].find(' ') {
            Some(space) => from += space + 1,
            None => break,
        }
    }
    within.or_else(|| skips(listed, typed).then_some(Met::Skips))
}

/// Whether `listed` begins with `typed`, its spaces aside: and if so, whether
/// that is all of it, and whether it ends with a word.
fn runs(listed: &str, typed: &str) -> Option<(bool, bool)> {
    let mut rest = listed.bytes();
    let mut ran = false;
    for want in typed.bytes() {
        let mut have = rest.next()?;
        if have == b' ' {
            ran = true;
            have = rest.next()?;
        }
        if have != want {
            return None;
        }
    }
    let next = rest.next();
    (!ran || typed.len() >= RUNS_ON).then_some((next.is_none(), matches!(next, None | Some(b' ' | b':' | b','))))
}

/// Whether `typed` is whole words of `listed`, in order, one of them or more
/// left out: "trai tim mau do" typed `traitimdo`.
fn skips(listed: &str, typed: &str) -> bool {
    if typed.len() < RUNS_ON || !listed.contains(' ') {
        return false;
    }
    let (mut rest, mut took) = (typed, 0);
    for word in listed.split(' ') {
        if let Some(after) = rest.strip_prefix(word) {
            rest = after;
            took += 1;
        }
    }
    rest.is_empty() && took > 1
}

/// What may have been meant by a word that is nothing: a slip from four
/// letters, two from eight, and never of the first.
fn guesses(reads: &[String], taste: &Taste<'_>, most: usize) -> Found {
    let mut all: Vec<(f64, u16)> = Vec::new();
    for read in reads {
        let typed: Vec<u8> = fold(read).into_bytes();
        let slips = match typed.len() {
            0..=3 => continue,
            4..=7 => 1,
            _ => 2,
        };
        for word in WORDS {
            let chat = matches!(word.kind, Kind::Chat(_));
            if (chat && !taste.chat) || word.folded.as_bytes().first() != typed.first() {
                continue;
            }
            let listed: Vec<u8> = word.folded.bytes().filter(|b| *b != b' ').collect();
            if listed.len() + slips < typed.len() {
                continue;
            }
            let Some(off) = slipped(&typed, &listed, slips) else { continue };
            let kind = match word.kind {
                Kind::Chat(rank) => 8.0 - f64::from(rank),
                Kind::Name => 3.0,
                Kind::Word => 0.0,
            };
            let longer = listed.len().abs_diff(typed.len()) as f64 / 4.0;
            all.push((40.0 - 10.0 * off as f64 + kind - longer, word.at));
        }
    }
    Found { emoji: best(all, taste, most), guess: true }
}

/// How many slips turn `typed` into the beginning of `listed`, at most
/// `most`: a letter wrong, missing, extra, or two changed about.
fn slipped(typed: &[u8], listed: &[u8], most: usize) -> Option<usize> {
    let listed = &listed[..listed.len().min(typed.len() + most)];
    let mut rows = [vec![0; listed.len() + 1], (0..=listed.len()).collect::<Vec<usize>>(), vec![0; listed.len() + 1]];
    for (i, typed_here) in typed.iter().enumerate() {
        let [two_back, back, now] = &mut rows;
        now[0] = i + 1;
        let mut least = now[0];
        for (j, listed_here) in listed.iter().enumerate() {
            let mut slips = (back[j + 1] + 1).min(now[j] + 1).min(back[j] + usize::from(typed_here != listed_here));
            if i > 0 && j > 0 && *typed_here == listed[j - 1] && typed[i - 1] == *listed_here {
                slips = slips.min(two_back[j - 1] + 1);
            }
            now[j + 1] = slips;
            least = least.min(slips);
        }
        if least > most {
            return None;
        }
        rows.rotate_left(1);
    }
    let from = typed.len().saturating_sub(most).min(listed.len());
    rows[1][from..].iter().min().copied().filter(|slips| *slips <= most)
}

/// The emoji written `emoji`, with or without its variation selector.
pub fn named(emoji: &str) -> Option<&'static Emoji> {
    let same = |other: &str| other.chars().filter(|c| *c != '\u{fe0f}').eq(emoji.chars().filter(|c| *c != '\u{fe0f}'));
    EMOJI.iter().find(|one| same(one.emoji))
}

impl Emoji {
    /// In skin tone `tone`, 1 to 5, or as it is.
    pub fn in_tone(&self, tone: usize) -> &'static str {
        tone.checked_sub(1).and_then(|at| self.tones.get(at)).copied().unwrap_or(self.emoji)
    }

    /// The same, as it is where `undrawn` lists its first tone: this macOS
    /// draws the emoji, and its tones as two or three pictures.
    pub fn in_drawn_tone(&self, tone: usize, undrawn: &[String]) -> &'static str {
        let without = self.tones.first().is_some_and(|first| undrawn.iter().any(|one| one == first));
        self.in_tone(if without { 0 } else { tone })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn typed(word: &str) -> Vec<&'static str> {
        found(word, word)
    }

    fn found(word: &str, raw: &str) -> Vec<&'static str> {
        find(word, raw, &Taste { chat: true, ..Taste::default() }, 6).emoji.iter().map(|one| one.emoji).collect()
    }

    fn first(word: &str) -> &'static str {
        typed(word).first().copied().unwrap_or("-")
    }

    fn is(emoji: &str, other: &str) -> bool {
        named(emoji).map(|one| one.emoji) == named(other).map(|one| one.emoji)
    }

    #[test]
    fn the_words_people_type_find_what_they_mean() {
        for (word, emoji) in [
            ("fire", "🔥"), ("lửa", "🔥"), ("lua", "🔥"), ("luwra", "🔥"), ("huhu", "😭"), ("huhuhuhu", "😭"), ("hihi", "😁"), ("haha", "😂"), ("okeee", "👌"),
            ("chair", "🪑"), ("cat", "🐈"), ("pizza", "🍕"), ("redheart", "❤️"), ("red_heart", "❤️"), ("thumbsup", "👍"), ("vietnam", "🇻🇳"), ("colen", "💪"), ("coslen", "💪"),
            ("banhmi", "🥖"), ("traitim", "❤️"), ("traitimdo", "❤️"), ("tim", "❤️"), ("cuowif", "😂"), ("cưới", "💒"),
        ] {
            assert!(is(first(word), emoji), "{word}: {:?}", typed(word));
        }
        assert!(typed("matcuoi").iter().all(|emoji| named(emoji).is_some_and(|one| one.vi.contains("cười") || one.vi.contains("mặt"))), "{:?}", typed("matcuoi"));
        assert!(!typed("xelawn").is_empty());
    }

    #[test]
    fn a_face_is_read_with_the_trigger_and_without_it() {
        let taste = Taste { chat: true, ..Taste::default() };
        let after = |trigger: &str, word: &str| super::typed(trigger, word, word, &taste, 6);
        let first = |trigger: &str, word: &str| after(trigger, word).emoji.first().map_or("-", |one| one.emoji);
        for (trigger, word, emoji) in [
            (":", ")", "🙂"), (":", "-)", "🙂"), (":", "))", "😂"), (":", ")))))", "😂"), (":", "(", "😞"), (":", "((", "😭"), (":", "'(", "😭"),
            (":", "D", "😃"), (":", "-D", "😃"), (":", "P", "😛"), (":", "v", "😆"), (":", "3", "😺"), (":", "*", "😘"), (":", "/", "😕"), (":", "|", "😐"),
            // The trigger opens, and the face is what follows.
            (":", ":)", "🙂"), (":", ":-)", "🙂"), (":", ":D", "😃"), (":", ";)", "😉"), (":", "<3", "❤️"), (":", "</3", "💔"), (":", ">_<", "😣"), (":", "^^", "😊"),
            (":", "T_T", "😭"), (":", "xD", "😂"), (":", "+1", "👍"), (":", ">:(", "😡"),
            // Whatever it is.
            (";", ")", "😉"), (";", ":)", "🙂"), (";", "<3", "❤️"), ("!", ":)", "🙂"), ("#", ":((", "😭"), ("\\", "o/", "🙌"), ("\\", ":D", "😃"),
            // Words as they were, and as chat apps close them.
            (":", "dog", "🐕"), (":", "fire", "🔥"), (":", "fire:", "🔥"), (":", "red_heart:", "❤️"), (":", "thumbs-up", "👍"), (":", "huhu", "😭"),
        ] {
            assert!(is(first(trigger, word), emoji), "{trigger}{word}: {:?}", after(trigger, word).emoji.iter().map(|one| one.emoji).collect::<Vec<_>>());
            assert!(!after(trigger, word).guess, "{trigger}{word}");
        }
        // The end of a sentence is no slip of a word, which Return would take.
        for word in ["fire.", "fire,", "fire)", "rokcet!", "(a)", "]}"] {
            assert!(after(":", word).emoji.is_empty(), "{word}: {:?}", first(":", word));
        }
        assert!(after(":", "rokcet").guess);
    }

    /// However it is typed, and whatever has made it a word yet.
    #[test]
    fn one_word_typed_four_ways_is_one_word() {
        let want = typed("chịu");
        assert!(want.contains(&"🤷"), "{want:?}");
        for keys in ["chiuj", "chiju", "chi5u", "chiu5"] {
            assert_eq!(typed(keys), want, "{keys}");
            assert_eq!(found("chịu", keys), want, "{keys}, made into the word already");
        }
    }

    /// Telex typing turns some English words into others: the keys still say
    /// which was meant.
    #[test]
    fn an_english_word_an_input_method_changed_is_still_found() {
        for (made, keys, emoji) in [("fỉe", "fire", "🔥"), ("bos", "boss", "🐱"), ("clas", "class", "🏫"), ("cofê", "coffee", "☕")] {
            let got = found(made, keys);
            assert_eq!(got.first(), typed(keys).first(), "{keys}: {got:?}, wanted near {emoji}");
        }
    }

    #[test]
    fn a_slip_is_a_guess_and_a_word_is_not() {
        let taste = || Taste { chat: true, ..Taste::default() };
        for (word, emoji) in [("rokcet", "🚀"), ("birthdya", "🎂"), ("piza", "🍕"), ("haert", "❤️")] {
            let found = find(word, word, &taste(), 6);
            assert!(found.guess && found.emoji.iter().any(|one| is(one.emoji, emoji)), "{word}: {:?}", typed(word));
        }
        for word in ["fire", "matcuoi", "traitimdo"] {
            assert!(!find(word, word, &taste(), 6).guess, "{word}");
        }
        assert!(typed("lgtm").is_empty() && typed("xq").is_empty(), "{:?}", typed("lgtm"));
    }

    #[test]
    fn what_is_used_what_cannot_be_drawn_and_chat_words_off() {
        let plain = find("face", "face", &Taste::default(), 6).emoji;
        let used = Taste { used: vec![(plain[1].emoji, 1.0)], ..Taste::default() };
        assert_eq!(find("face", "face", &used, 6).emoji[0].emoji, plain[1].emoji);
        let undrawn = Taste { undrawn: vec!["🔥"], ..Taste::default() };
        assert!(find("fire", "fire", &undrawn, 6).emoji.iter().all(|one| one.emoji != "🔥"));
        let off = find("hihi", "hihi", &Taste::default(), 6);
        assert!(off.emoji.is_empty() || off.guess, "a chat word is no word with them off");
    }

    #[test]
    fn a_tone_is_the_emoji_s_own() {
        let thumb = named("👍").expect("listed");
        assert_eq!((thumb.in_tone(3), thumb.in_tone(0), thumb.in_tone(9)), ("👍🏽", "👍", "👍"));
        assert_eq!(named("🔥").expect("listed").in_tone(3), "🔥");
    }

    #[test]
    fn a_tone_this_macos_cannot_draw_is_left_off() {
        let undrawn = ["👯🏻".to_string(), "🩷".to_string()];
        assert_eq!(named("👯").expect("listed").in_drawn_tone(5, &undrawn), "👯");
        assert_eq!(named("👯").expect("listed").in_drawn_tone(5, &[]), "👯🏿");
        assert_eq!(named("👍").expect("listed").in_drawn_tone(5, &undrawn), "👍🏿");
    }

    #[test]
    fn letters_that_run_into_the_next_word_need_to_be_enough_of_them() {
        assert_eq!(met("mat cuoi", "matcuoi"), Some(Met::Whole));
        assert_eq!(met("mat cuoi to", "matcuoi"), Some(Met::Words));
        assert_eq!(met("ha to", "hat"), None);
        assert_eq!(met("trai tim mau do", "traitimdo"), Some(Met::Skips));
        assert_eq!(met("red heart", "heart"), Some(Met::Within));
        assert_eq!(met("red heart", "hea"), Some(Met::WithinBegins));
    }
}
