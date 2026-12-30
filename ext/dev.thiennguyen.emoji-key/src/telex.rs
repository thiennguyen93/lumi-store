//! What the keys of a Vietnamese word spell, in Telex and in VNI: `chiuj`,
//! `chiju`, `chi5u` and `chiu5` are all "chịu". For somebody whose input method
//! is off, or runs outside Lumi and has not made the word yet. The marks may
//! come anywhere in the word, as people type them.

use crate::letters::{is_vowel, toned};

/// The word `keys` spell in Telex, or `None` when nothing in them is a mark.
pub fn telex(keys: &str) -> Option<String> {
    let (mut word, mut tone, mut marked): (Vec<char>, usize, bool) = (Vec::new(), 0, false);
    for key in keys.chars() {
        let voiced = word.iter().any(|c| is_vowel(*c));
        match key {
            's' | 'f' | 'r' | 'x' | 'j' if voiced => {
                tone = "sfrxj".find(key).map_or(0, |at| at + 1);
                marked = true;
            }
            'z' if tone > 0 => tone = 0,
            'a' | 'e' | 'o' if doubled(&mut word, key) => marked = true,
            'd' if word.first() == Some(&'d') => {
                word[0] = 'đ';
                marked = true;
            }
            'w' => {
                if !horned(&mut word, &['a', 'o', 'u']) {
                    word.push('ư');
                }
                marked = true;
            }
            _ => word.push(key),
        }
    }
    marked.then(|| place(word, tone)).flatten()
}

/// The word `keys` spell in VNI.
pub fn vni(keys: &str) -> Option<String> {
    let (mut word, mut tone, mut marked): (Vec<char>, usize, bool) = (Vec::new(), 0, false);
    for key in keys.chars() {
        let voiced = word.iter().any(|c| is_vowel(*c));
        let took = match key {
            '1'..='5' if voiced => {
                tone = key as usize - '0' as usize;
                true
            }
            '0' if tone > 0 => {
                tone = 0;
                true
            }
            '6' => last_of(&mut word, &['a', 'e', 'o'], hat),
            '7' => horned(&mut word, &['o', 'u']),
            '8' => last_of(&mut word, &['a'], |_| 'ă'),
            '9' => last_of(&mut word, &['d'], |_| 'đ'),
            _ => false,
        };
        if took {
            marked = true;
        } else {
            word.push(key);
        }
    }
    marked.then(|| place(word, tone)).flatten()
}

fn hat(letter: char) -> char {
    match letter {
        'a' => 'â',
        'e' => 'ê',
        other if other == 'o' => 'ô',
        other => other,
    }
}

/// The last of `letters` in `word` made into something else.
fn last_of(word: &mut [char], letters: &[char], made: fn(char) -> char) -> bool {
    match word.iter().rposition(|c| letters.contains(c)) {
        Some(at) => {
            word[at] = made(word[at]);
            true
        }
        None => false,
    }
}

/// `uo` to `ươ` together, or the last of `letters` alone.
fn horned(word: &mut [char], letters: &[char]) -> bool {
    if let Some(at) = word.windows(2).position(|pair| pair == ['u', 'o']) {
        word[at] = 'ư';
        word[at + 1] = 'ơ';
        return true;
    }
    last_of(word, letters, |c| match c {
        'a' => 'ă',
        'o' => 'ơ',
        _ => 'ư',
    })
}

/// `aa`, `ee`, `oo`: the second may come later in the same syllable, `yeue`,
/// but never past a consonant and into another one.
fn doubled(word: &mut [char], key: char) -> bool {
    let Some(at) = word.iter().rposition(|c| *c == key) else { return false };
    let mut closed = false;
    for letter in &word[at + 1..] {
        if !is_vowel(*letter) {
            closed = true;
        } else if closed {
            return false;
        }
    }
    word[at] = hat(key);
    true
}

/// The tone on the vowel it is written over.
fn place(mut word: Vec<char>, tone: usize) -> Option<String> {
    if tone == 0 {
        return Some(word.into_iter().collect());
    }
    let mut from = word.iter().position(|c| is_vowel(*c))?;
    // The u of `qu` and the i of `gi` are part of the consonant.
    if word.starts_with(&['q', 'u']) || (word.starts_with(&['g', 'i']) && word.get(2).is_some_and(|c| is_vowel(*c))) {
        from = 2;
    }
    let to = from + word.get(from..)?.iter().take_while(|c| is_vowel(**c)).count();
    if from == to {
        return None;
    }
    let vowels: String = word[from..to].iter().collect();
    let at = match word[from..to].iter().rposition(|c| "ăâêôơư".contains(*c)) {
        Some(at) => from + at,
        None => match to - from {
            1 => from,
            3 => from + 1,
            _ if to < word.len() || ["oa", "oe", "uy"].contains(&vowels.as_str()) => from + 1,
            _ => from,
        },
    };
    word[at] = toned(word[at], tone);
    Some(word.into_iter().collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_word_is_read_with_its_marks_anywhere() {
        for (keys, word) in [
            ("chiuj", "chịu"), ("chiju", "chịu"), ("cuwowif", "cười"), ("cuowfi", "cười"), ("cuoiwf", "cười"), ("yeeu", "yêu"),
            ("yeue", "yêu"), ("luwra", "lửa"), ("ddoongf", "đồng"), ("nguyeenx", "nguyễn"), ("quas", "quá"), ("buoonf", "buồn"), ("khocs", "khóc"),
        ] {
            assert_eq!(telex(keys).as_deref(), Some(word), "{keys}");
        }
        for (keys, word) in [("chi5u", "chịu"), ("chiu5", "chịu"), ("cu7o7i2", "cười"), ("cuoi72", "cười"), ("ye6u", "yêu"), ("yeu6", "yêu"), ("lua73", "lửa"), ("d9o6ng2", "đồng")] {
            assert_eq!(vni(keys).as_deref(), Some(word), "{keys}");
        }
        for plain in ["chiu", "fun", "", "lgtm"] {
            assert_eq!((telex(plain), vni(plain)), (None, None), "{plain}");
        }
    }
}
