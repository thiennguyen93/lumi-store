// Finding an emoji by what somebody types: its names and words in English and
// Vietnamese (emoji.js), and the words people chat with (words.js).

import { EMOJI } from "./emoji.js";
import { KAOMOJI } from "./kaomoji.js";
import { FACES, WORDS } from "./words.js";

/** Lower case, no accents: `Cười` → `cuoi`. */
export const fold = (text) =>
  text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");

const bare = (emoji) => emoji.replace(/\ufe0f/g, "");

/** `{at, emoji, en, vi, group, tones, version, words, folded}`, in the order
 *  they are shown. */
export const ALL = EMOJI.map(([emoji, en, vi, more, group, tones, version], at) => {
  // A flag is "flag: Vietnam"; its country is a word for it too.
  const country = group === 9 ? [vi, en].map((name) => name.split(": ")[1]) : [];
  const words = [vi, en, ...more.split("|"), ...country].filter(Boolean).map((word) => word.toLowerCase().normalize("NFC"));
  return { at, emoji, en, vi, group, tones, version, words, folded: words.map(fold) };
});

const BARE = new Map(ALL.map((one) => [bare(one.emoji), one]));

/** The emoji written `emoji`, with or without its variation selector. */
export const find = (emoji) => BARE.get(bare(emoji));

/** `one` in a skin tone, 1 light to 5 dark; as it is for 0, or with none. */
export const inTone = (one, tone) => (tone && one.tones[tone - 1]) || one.emoji;

/** A chat word as it is meant: letters held down once (`okeee`), a syllable
 *  said again twice (`hihihi`), a mark twice (`:))))`), a face without its
 *  nose (`:-)`). */
export function squash(text) {
  let said = text.trim().replace(/\s+/g, " ");
  if (/^(\p{L})\1+$/u.test(said)) return said[0] + said[0];
  said = said.replace(/(\p{L})\1+/gu, "$1").replace(/([^\p{L}\p{N}\s])\1+/gu, "$1$1");
  said = said.replace(/_+/g, "_").replace(/^(>?[:;=]'?)-(?=$|[^\s-])/, "$1");
  const syllable = said.replace(/ /g, "").match(/^(\p{L}{2,4}?)\1+$/u)?.[1];
  return syllable ? syllable + syllable : said;
}

const read = (lines, face) => lines.flatMap(([words, emoji]) => {
  const found = [...new Intl.Segmenter("en", { granularity: "grapheme" }).segment(emoji)].map((part) => find(part.segment)).filter(Boolean);
  return words.split(", ").map((word) => {
    const said = squash(word.toLowerCase().normalize("NFC"));
    return { said, folded: squash(fold(said)), found, face };
  });
});
const CHAT = [...read(FACES, true), ...read(WORDS, false)];

// What a match is worth. A chat word beats any dictionary word; typed with
// accents, a word whose accents differ is worth less than one that matches.
const CHAT_EXACT = 240;
const CHAT_FOLDED = 220;

function chatScores(query, chat) {
  const said = squash(query);
  const folded = squash(fold(query));
  const plain = fold(query) === query;
  const scores = new Map();
  for (const word of CHAT) {
    if (!chat && !word.face) continue;
    let worth = 0;
    if (word.said === said) worth = CHAT_EXACT;
    else if (word.folded === folded) worth = plain ? CHAT_FOLDED : 62;
    // One letter begins too many words; one mark is somebody starting a face.
    else if ((folded.length > 1 || (word.face && !/[\p{L}\p{N}]/u.test(folded))) && (plain ? word.folded.startsWith(folded) : word.said.startsWith(said))) worth = 54;
    if (!worth) continue;
    const step = worth >= CHAT_FOLDED ? 9 : 2;
    word.found.forEach((one, at) => scores.set(one, Math.max(scores.get(one) ?? 0, worth - at * step)));
  }
  return scores;
}

/** The longest chat phrase inside a sentence: `hom nay vui qua` → `vui quá`. */
function phraseIn(query) {
  const said = ` ${squash(fold(query))} `;
  return CHAT.filter((word) => word.folded.length > 1 && said.includes(` ${word.folded} `)).sort((a, b) => b.folded.length - a.folded.length)[0];
}

function worthOf(one, query, folded, loose) {
  let best = 0;
  one.folded.forEach((word, at) => {
    const name = at < 2;
    let worth = 0;
    if (word === folded) worth = one.group === 9 ? 125 : name ? 100 : 90;
    else if (word.startsWith(`${folded} `)) worth = name ? 80 : 66;
    else if (` ${word} `.includes(` ${folded} `)) worth = 60;
    else if (word.startsWith(folded)) worth = name ? 56 : 52;
    else if (` ${word}`.includes(` ${folded}`)) worth = 44;
    else if (loose && folded.length > 2 && word.includes(folded)) worth = 42;
    if (worth && query !== folded) worth += one.words[at].includes(query) ? 30 : -30;
    best = Math.max(best, worth);
  });
  if (!best) {
    const each = folded.split(/\s+/);
    if (each.length > 1 && each.every((part) => one.folded.some((word) => ` ${word}`.includes(` ${part}`)))) best = 30;
  }
  return best;
}

const MOST = 120;

/**
 * The emoji for `text`, best first. `used` is how much each is used, by
 * emoji, 0 to 1: enough to put a favourite first among equals. `shown` says
 * whether an emoji can be shown at all; `chat` turns the chat words on, and
 * leaves the faces.
 */
export function search(text, { used = () => 0, shown = () => true, chat = true } = {}) {
  const typed = text.trim().toLowerCase().normalize("NFC");
  // `:fire:` or `:red_heart`, as chat apps spell an emoji.
  const query = /^:[\p{L}_]{2,}:?$/u.test(typed) ? typed.replace(/:/g, "").replace(/_/g, " ").trim() : typed;
  if (!query) return [];
  const folded = fold(query);
  const said = chatScores(query, chat);
  const run = (loose) =>
    ALL.filter(shown)
      .map((one) => {
        const word = worthOf(one, query, folded, loose);
        return [Math.max(word && word + used(one) * 30, said.has(one) ? said.get(one) + used(one) * 8 : 0), one];
      })
      .filter(([worth]) => worth > 0);
  let found = run(false);
  if (!found.length) {
    // Nothing starts with it: a phrase inside a sentence, or letters inside
    // a word.
    const phrase = chat && phraseIn(query);
    if (phrase) phrase.found.forEach((one, at) => said.set(one, CHAT_FOLDED - at));
    found = run(!phrase);
  }
  return found
    .sort((a, b) => b[0] - a[0] || a[1].at - b[1].at)
    .slice(0, MOST)
    .map(([, one]) => one);
}

/** Every kaomoji, in the shape of an emoji, with `kaomoji` its place in the
 *  list of moods. */
export const KAO = KAOMOJI.flatMap(([en, vi, words, faces], mood) => {
  const said = [...words.split(", "), en, vi, "kaomoji"].map((word) => squash(word.toLowerCase().normalize("NFC")));
  const folded = said.map((word) => squash(fold(word)));
  return faces.map((emoji) => ({ emoji, en, vi, tones: [], kaomoji: mood + 1, said, folded }));
});

/** The moods' names, in order. */
export const MOODS = KAOMOJI.map(([en, vi]) => [en, vi]);
const KAO_BY = new Map(KAO.map((one) => [one.emoji, one]));

/** An emoji or a kaomoji by its text. */
export const findAny = (text) => KAO_BY.get(text) ?? find(text);

/** The kaomoji for `text`: moods it names first, then moods it begins. */
export function searchKaomoji(text, most) {
  const query = text.trim().toLowerCase().normalize("NFC");
  if (!query) return [];
  const [said, folded, plain] = [squash(query), squash(fold(query)), fold(query) === query];
  const worth = (one) => {
    if (one.said.includes(said) || (plain && one.folded.includes(folded))) return 3;
    if (folded.length > 1 && (plain ? one.folded : one.said).some((word) => word.startsWith(plain ? folded : said))) return 2;
    if (one.folded.some((word) => word.length > 2 && ` ${folded} `.includes(` ${word} `))) return 1;
    return 0;
  };
  const found = KAO.map((one) => [worth(one), one]).filter(([each]) => each);
  const best = Math.max(0, ...found.map(([each]) => each));
  const moods = new Map();
  for (const [each, one] of found) if (each === best) moods.set(one.kaomoji, [...(moods.get(one.kaomoji) ?? []), one]);
  // Two moods for one word ("dien"): three of each in turn, not all of the
  // first.
  const mixed = [];
  const held = [...moods.values()];
  for (let at = 0; held.some((mood) => at < mood.length); at += 3) for (const mood of held) mixed.push(...mood.slice(at, at + 3));
  return mixed.slice(0, most);
}
