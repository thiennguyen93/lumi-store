// node --test "test/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { ALL, KAO, find, findAny, inTone, search, searchKaomoji, squash } from "../ui/search.js";
import { FACES, WORDS } from "../ui/words.js";

const first = (text, options) => search(text, options)[0]?.emoji;
const top = (text, most = 5) => search(text).slice(0, most).map((one) => one.emoji);
const graphemes = (text) => [...new Intl.Segmenter("en", { granularity: "grapheme" }).segment(text)].map((part) => part.segment);

test("every emoji in the word list is one the panel has", () => {
  for (const [words, emoji] of [...FACES, ...WORDS]) for (const one of graphemes(emoji)) assert.ok(find(one), `${words}: ${one}`);
});

test("no word is listed twice", () => {
  const seen = new Set();
  for (const word of [...FACES, ...WORDS].flatMap(([words]) => words.split(", "))) {
    const said = squash(word.toLowerCase());
    if (/^[bd8]-?\)$/.test(word)) continue; // with and without its nose
    assert.ok(!seen.has(said), word);
    seen.add(said);
  }
});

test("every chat word, typed as written, finds its first emoji first", () => {
  for (const [words, emoji] of [...FACES, ...WORDS]) for (const word of words.split(", ")) assert.equal(find(first(word)), find(graphemes(emoji)[0]), word);
});

test("letters held down and syllables said again are the same word", () => {
  for (const [typed, meant] of [["hihihihi", "hihi"], ["ha ha ha", "haha"], ["huhuhu", "huhu"], ["okeee", "oke"], [":))))", ":))"], ["zzzzz", "zz"]])
    assert.deepEqual(top(typed, 3), top(meant, 3), typed);
});

test("Vietnamese is found with and without accents", () => {
  assert.equal(first("cười"), "😂");
  assert.equal(first("cuoi"), "😂");
  assert.equal(first("pho"), "🍜");
  assert.equal(first("lửa"), "🔥");
  assert.equal(first("lua"), "🔥");
  assert.equal(first("cưới"), "💒");
  assert.equal(first("viet nam"), "🇻🇳");
});

test("English is found too", () => {
  assert.equal(first("fire"), "🔥");
  assert.equal(first("heart"), "❤️");
  assert.deepEqual(top("berry", 2), ["🍓", "🫐"]);
});

test("a sentence finds the phrase in it", () => {
  assert.equal(first("hom nay vui qua"), "😄");
  assert.equal(first("met qua troi"), "😮‍💨");
});

test("part of a word does not push in", () => {
  assert.ok(!top("oke", 20).includes("😜"));
  assert.ok(!top("hic", 20).includes("💖"));
});

test("a face is found with a nose, in capitals and as it is typed", () => {
  for (const [typed, meant] of [[":-)", "🙂"], [":-(", "😞"], [";-)", "😉"], [":-D", "😃"], [":D", "😃"], ["XD", "😂"], [":-P", "😛"], [">:-(", "😡"], ["T__T", "😭"], ["-__-", "😑"], ["O_o", "😳"], [":((((", "😭"], ["=))))", "🤣"], ["vui :)", "😄"]])
    assert.equal(find(first(typed)), find(meant), typed);
  for (const begun of [":", ";", "=", "<", ">", "^", "-", ":-", ";-", ":'"]) assert.ok(search(begun).length, begun);
});

test("an emoji spelled as chat apps do is found", () => {
  for (const [typed, meant] of [[":fire:", "🔥"], [":fire", "🔥"], [":red_heart:", "❤️"], [":pizza", "🍕"], [":dog:", "🐕"]]) assert.equal(find(first(typed)), find(meant), typed);
});

test("faces are found with the chat words off", () => {
  assert.equal(first(":)", { chat: false }), "🙂");
  assert.equal(find(first("<3", { chat: false })), find("❤️"));
});

test("chat words can be turned off", () => {
  assert.deepEqual(search("hihi", { chat: false }), []);
  assert.equal(first("fire", { chat: false }), "🔥");
});

test("a favourite comes first among equals", () => {
  const before = search("face")[0];
  const other = search("face")[1];
  assert.notEqual(before, other);
  assert.equal(search("face", { used: (one) => (one === other ? 1 : 0) })[0], other);
});

test("nothing for nothing", () => {
  assert.deepEqual(search("  "), []);
  assert.deepEqual(search("xyzzy"), []);
});

test("a tone is the emoji's own, or none", () => {
  assert.equal(inTone(find("👍"), 3), "👍🏽");
  assert.equal(inTone(find("👍"), 0), find("👍").emoji);
  assert.equal(inTone(find("🔥"), 3), "🔥");
  assert.equal(ALL.length > 1800, true);
});

const mood = (text, most = 9) => searchKaomoji(text, most)[0]?.en;

test("a kaomoji is found by its mood, as an emoji is", () => {
  for (const [typed, meant] of [["huhu", "Sad"], ["huhuhu", "Sad"], ["khoc", "Sad"], [":(", "Sad"], ["chiu", "Shrug"], ["shrug", "Shrug"], ["lật bàn", "Table flip"], ["meo", "Animals"], ["cat", "Animals"], ["yêu", "Love"], ["co len", "Cheer"], ["hom nay met qua", "Tired, sleepy"]])
    assert.equal(mood(typed), meant, typed);
  for (const typed of ["fire", "pho", "xyzzy", " "]) assert.deepEqual(searchKaomoji(typed, 9), [], typed);
});

test("a word of two moods finds some of each", () => {
  assert.deepEqual([...new Set(searchKaomoji("dien", 9).map((one) => one.en))], ["Angry", "Table flip"]);
});

test("every kaomoji is there once, and none is an emoji", () => {
  assert.equal(new Set(KAO.map((one) => one.emoji)).size, KAO.length);
  for (const one of KAO) {
    assert.equal(findAny(one.emoji), one);
    assert.equal(find(one.emoji), undefined, one.emoji);
  }
});
