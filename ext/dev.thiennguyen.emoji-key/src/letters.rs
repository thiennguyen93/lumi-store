//! Vietnamese letters: their accents off and on. Shared with `build.rs`, which
//! writes the index in the same letters the search reads.

/// Each vowel and its five tones: none, sắc, huyền, hỏi, ngã, nặng.
const TONES: [&str; 12] = [
    "aáàảãạ", "ăắằẳẵặ", "âấầẩẫậ", "eéèẻẽẹ", "êếềểễệ", "iíìỉĩị", "oóòỏõọ", "ôốồổỗộ", "ơớờởỡợ", "uúùủũụ", "ưứừửữự", "yýỳỷỹỵ",
];

/// Letters other languages lend emoji their names in.
const LENT: [(char, char); 6] = [('ñ', 'n'), ('ç', 'c'), ('ä', 'a'), ('ö', 'o'), ('ü', 'u'), ('å', 'a')];

/// A vowel's row and column in [`TONES`].
fn placed(letter: char) -> Option<(usize, usize)> {
    TONES.iter().enumerate().find_map(|(row, vowel)| vowel.chars().position(|c| c == letter).map(|tone| (row, tone)))
}

pub fn is_vowel(letter: char) -> bool {
    placed(letter).is_some()
}

/// `letter` with tone `tone`, 0 to 5. Not a vowel, it is as it was.
pub fn toned(letter: char, tone: usize) -> char {
    placed(letter).and_then(|(row, _)| TONES[row].chars().nth(tone)).unwrap_or(letter)
}

/// `Cười` → `cuoi`: lower case, no accents.
pub fn fold(text: &str) -> String {
    text.chars().flat_map(char::to_lowercase).map(plain).collect()
}

fn plain(letter: char) -> char {
    if letter.is_ascii() {
        return letter;
    }
    if letter == 'đ' {
        return 'd';
    }
    match placed(letter) {
        Some((row, _)) => ['a', 'a', 'a', 'e', 'e', 'i', 'o', 'o', 'o', 'u', 'u', 'y'][row],
        None => LENT.iter().find(|(lent, _)| *lent == letter).map_or(letter, |(_, plain)| *plain),
    }
}

/// A typed face as it is meant: lower case, a letter or `_` held down once, any
/// other mark twice (`:))))`), and without its nose (`:-)`). `squash` in
/// ui/search.js.
pub fn face(text: &str) -> String {
    let letters: Vec<char> = text.to_lowercase().chars().collect();
    if letters.len() > 1 && letters[0].is_alphabetic() && letters.iter().all(|c| *c == letters[0]) {
        return letters[..2].iter().collect();
    }
    let mut kept: Vec<char> = Vec::new();
    for letter in letters {
        let most = if letter.is_alphabetic() || letter == '_' { 1 } else if letter.is_numeric() { usize::MAX } else { 2 };
        if kept.iter().rev().take_while(|before| **before == letter).count() < most {
            kept.push(letter);
        }
    }
    let mut nose = usize::from(kept.first() == Some(&'>'));
    if matches!(kept.get(nose), Some(':' | ';' | '=')) {
        nose += 1;
        nose += usize::from(kept.get(nose) == Some(&'\''));
        if kept.get(nose) == Some(&'-') && kept.get(nose + 1) != Some(&'-') {
            kept.remove(nose);
        }
    }
    kept.into_iter().collect()
}

/// A chat word as it is meant: letters held down once (`okeee`), one letter
/// said again twice (`kkkk`), a syllable said again twice (`hihihi`).
/// `squash` in ui/search.js.
pub fn squash(word: &str) -> String {
    let letters: Vec<char> = word.chars().collect();
    if letters.len() > 1 && letters.iter().all(|c| *c == letters[0]) {
        return letters[..2].iter().collect();
    }
    let mut once: Vec<char> = Vec::new();
    for letter in letters {
        if once.last() != Some(&letter) {
            once.push(letter);
        }
    }
    for size in 2..=4 {
        let syllable = &once[..size.min(once.len())];
        if once.len() > size && once.len() % size == 0 && once.chunks(size).all(|chunk| chunk == syllable) {
            return [syllable, syllable].concat().iter().collect();
        }
    }
    once.into_iter().collect()
}
