//! What a person has pinned, and what they use.

use serde::{Deserialize, Serialize};

/// The most emoji kept as used: more than three rows of the widest panel.
const MOST_USED: usize = 60;
const MOST_PINNED: usize = 100;

/// A use counts half as much after this long, so an emoji of last winter
/// makes way for this week's.
const HALF_LIFE_SECS: f64 = 30.0 * 24.0 * 3600.0;

/// The longest emoji by far is a family or a flag of tags, under 40 bytes.
const LONGEST: usize = 64;

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Mine {
    /// In the order they were pinned.
    pub pins: Vec<String>,
    /// Most used first.
    pub used: Vec<Used>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Used {
    pub emoji: String,
    /// How much it is used, as of `at`.
    pub weight: f64,
    /// Seconds since 1970.
    pub at: u64,
}

impl Used {
    fn weight_at(&self, now: u64) -> f64 {
        self.weight * 0.5_f64.powf(now.saturating_sub(self.at) as f64 / HALF_LIFE_SECS)
    }
}

/// The panel's own list of kaomoji, one mood of it a line.
const KAOMOJI: &str = include_str!("../ui/kaomoji.js");

/// Whether `text` is one of the kaomoji the panel shows.
fn is_kaomoji(text: &str) -> bool {
    KAOMOJI
        .lines()
        .filter_map(|line| serde_json::from_str::<(String, String, String, Vec<String>)>(line.trim().trim_end_matches(',')).ok())
        .any(|(_, _, _, faces)| faces.iter().any(|face| face == text))
}

/// `emoji` when it could be one: short, and nothing a line of text is made
/// of, or a kaomoji of the panel's own. The page sends only its own list;
/// this keeps a mistake there from being typed into somebody's document.
pub fn checked(emoji: &str) -> Result<&str, String> {
    if is_kaomoji(emoji) {
        return Ok(emoji);
    }
    if emoji.is_empty() || emoji.len() > LONGEST || emoji.chars().any(|c| c.is_control() || c.is_ascii_alphabetic()) {
        return Err("That is not an emoji.".to_string());
    }
    Ok(emoji)
}

impl Mine {
    pub fn use_one(&mut self, emoji: &str, now: u64) {
        match self.used.iter_mut().find(|used| used.emoji == emoji) {
            Some(used) => {
                used.weight = used.weight_at(now) + 1.0;
                used.at = now;
            }
            None => self.used.push(Used { emoji: emoji.to_string(), weight: 1.0, at: now }),
        }
        self.used.sort_by(|a, b| b.weight_at(now).total_cmp(&a.weight_at(now)).then(b.at.cmp(&a.at)));
        // The one just used stays, whatever the others weigh.
        if self.used.len() > MOST_USED {
            let last = self.used.iter().rposition(|used| used.emoji != emoji).expect("more than one");
            self.used.remove(last);
        }
    }

    pub fn toggle_pin(&mut self, emoji: &str) {
        let before = self.pins.len();
        self.pins.retain(|pin| pin != emoji);
        if self.pins.len() == before && before < MOST_PINNED {
            self.pins.push(emoji.to_string());
        }
    }

    /// Only what could have been written here.
    pub fn cleaned(mut self) -> Self {
        self.pins.retain(|pin| checked(pin).is_ok());
        self.pins.truncate(MOST_PINNED);
        self.used.retain(|used| checked(&used.emoji).is_ok() && used.weight.is_finite() && used.weight >= 0.0);
        self.used.truncate(MOST_USED);
        self
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const DAY: u64 = 24 * 3600;

    fn order(mine: &Mine) -> Vec<&str> {
        mine.used.iter().map(|used| used.emoji.as_str()).collect()
    }

    #[test]
    fn the_most_used_comes_first() {
        let mut mine = Mine::default();
        for emoji in ["😂", "👍", "😂"] {
            mine.use_one(emoji, 1000);
        }
        assert_eq!(order(&mine), ["😂", "👍"]);
    }

    #[test]
    fn an_old_favourite_makes_way() {
        let mut mine = Mine::default();
        for _ in 0..5 {
            mine.use_one("🎄", 0);
        }
        for _ in 0..2 {
            mine.use_one("🌸", 90 * DAY);
        }
        assert_eq!(order(&mine), ["🌸", "🎄"]);
    }

    #[test]
    fn a_new_one_is_kept_when_the_list_is_full() {
        let mut mine = Mine::default();
        for at in 0..MOST_USED {
            let emoji = char::from_u32(0x1F400 + at as u32).unwrap().to_string();
            mine.use_one(&emoji, 10);
            mine.use_one(&emoji, 10);
        }
        mine.use_one("✅", 10);
        assert_eq!(mine.used.len(), MOST_USED);
        assert!(order(&mine).contains(&"✅"));
    }

    #[test]
    fn a_pin_goes_on_and_off() {
        let mut mine = Mine::default();
        mine.toggle_pin("🔥");
        mine.toggle_pin("🙏");
        mine.toggle_pin("🔥");
        assert_eq!(mine.pins, ["🙏"]);
    }

    #[test]
    fn only_an_emoji_is_written() {
        for good in ["😂", "👍🏽", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "👨‍👩‍👧‍👦", "#️⃣", "1️⃣"] {
            assert!(checked(good).is_ok(), "{good}");
        }
        for bad in ["", "hello", "😂\n", "rm -rf"] {
            assert!(checked(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn a_kaomoji_is_written_only_from_the_list() {
        for good in ["(T_T)", "¯\\_(ツ)_/¯", "(x_x)", "\\(^o^)/", "m(_ _)m"] {
            assert!(checked(good).is_ok(), "{good}");
        }
        for bad in ["(T_T) rm", "Happy", "hihi", "Vui", "(T_T)\n"] {
            assert!(checked(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn what_is_put_back_is_cleaned() {
        let mine: Mine = serde_json::from_str(r#"{"pins":["🔥","no"],"used":[{"emoji":"😂","weight":-1,"at":0}]}"#).unwrap();
        assert_eq!(mine.cleaned(), Mine { pins: vec!["🔥".into()], used: vec![] });
    }
}
