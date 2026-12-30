// The panel: every emoji in its group, the search over them, and what the
// keys and the pointer do. The page is kept between openings, so it starts
// over as it is put away and the next opening shows it ready.

import { call, dragWindow, hideTip, mineOf, readSettings, resize, saveSettings, settled, showTip } from "./bridge.js";
import { HUES, SIZES } from "./look.js";
import { ALL, KAO, MOODS, find, findAny, inTone, search, searchKaomoji } from "./search.js";
import { useOne } from "./used.js";

const $ = (id) => document.getElementById(id);
const [root, query, clear, tone, groups, list, details, tones, menu, heading, group, app] = ["panel", "query", "clear", "tone", "groups", "list", "details", "tones", "menu", "heading", "group", "app"].map($);

let settings = settled({});
let mine = mineOf(null);
// How much of the list's top edge fades (panel.css): what is scrolled to stops
// this far short of it.
const SOFT = 6;
// The buttons as rows, and the one chosen.
let rows = [];
let row = 0;
let column = 0;
let saying = 0;
// The Kaomoji tab is a view of its own: its cells are wider, and its pinned and
// used are in it.
let inKaomoji = false;
// Where the person was when they began to search, to go back to once the
// search is cleared: `{row, column, one, top}`.
let place = null;
const wide = () => (settings.size === "large" ? 4 : 3);
const kaomojiOn = () => settings.kaomoji === "true";

const vi = () => settings.language === "vi";
const L = (english, vietnamese) => (vi() ? vietnamese : english);

const GROUPS = [
  [0, "😀", "Smileys", "Mặt cười"],
  [1, "👋", "People", "Con người"],
  [3, "🐻", "Animals & Nature", "Động vật & thiên nhiên"],
  [4, "🍜", "Food & Drink", "Đồ ăn & thức uống"],
  [5, "🚗", "Travel & Places", "Du lịch & địa điểm"],
  [6, "⚽", "Activities", "Hoạt động"],
  [7, "💡", "Objects", "Đồ vật"],
  [8, "❤️", "Symbols", "Ký hiệu"],
  [9, "🏁", "Flags", "Cờ"],
];

// --- What can be shown ------------------------------------------------------

// An emoji newer than this macOS is drawn as a box, or as its parts side by
// side. Only the newest can be, so only those are drawn and looked at.
const drawable = (() => {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 24;
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  pen.font = '18px "Apple Color Emoji"';
  pen.textBaseline = "top";
  const one = pen.measureText("😀").width;
  return (emoji) => {
    if (pen.measureText(emoji).width > one * 1.4) return false;
    pen.clearRect(0, 0, 24, 24);
    pen.fillText(emoji, 0, 2);
    const { data } = pen.getImageData(0, 0, 24, 24);
    for (let at = 0; at < data.length; at += 4) if (data[at + 3] && (data[at] !== data[at + 1] || data[at + 1] !== data[at + 2])) return true;
    return false;
  };
})();
const hidden = new Set(ALL.filter((one) => one.version >= 14 && !drawable(one.emoji)));
const shown = (one) => !hidden.has(one);
// Said once for the emoji beside the caret, which nothing can look at first.
call("undrawn", { emoji: [...hidden].map((one) => one.emoji) }).catch(() => {});

// --- Drawing ----------------------------------------------------------------

function make(tag, props = {}, ...children) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) name in made ? (made[name] = value) : made.setAttribute(name, value);
  made.append(...children);
  return made;
}

const button = (props, ...children) => make("button", { type: "button", tabIndex: -1, ...props }, ...children);
const glyph = (one, toned = Number(settings.tone)) => inTone(one, toned);
const names = (one) => (one.kaomoji ? [one.emoji, vi() ? one.vi : one.en] : vi() ? [one.vi, one.en] : [one.en, one.vi]);
const kept = (emoji) => emoji.map(findAny).filter((one) => one && (one.kaomoji || shown(one)));
const isPinned = (one) => mine.pins.includes(one.emoji);

function wear() {
  document.documentElement.lang = settings.language;
  for (const name of ["groups", "titles", "details", "enlarge"]) root.dataset[name] = settings[name];
  const style = document.documentElement.style;
  const size = SIZES[settings.size] ?? SIZES.medium;
  style.setProperty("--hue", HUES[settings.highlight] ?? HUES.blue);
  style.setProperty("--solid", Number(settings.solid) / 100);
  style.setProperty("--columns", settings.columns);
  style.setProperty("--glyph", `${Math.round(((size.width - 24) / Number(settings.columns)) * 0.6)}px`);
  resize(size).catch(() => {});
}

// What the component made of a search that found nothing here: names run
// together, or a slip of the keys (src/find.rs).
let forgiven = { text: "", emoji: [] };

function forgive(text) {
  forgiven = { text, emoji: [] };
  call("forgive", { text }).then((emoji) => {
    if (forgiven.text !== text || query.value !== text) return;
    forgiven.emoji = kept(emoji);
    if (forgiven.emoji.length) draw();
  }).catch(() => {});
}

/** What to show: what was searched for, the kaomoji, or every emoji. */
function sections() {
  if (query.value.trim()) {
    const most = Math.max(...mine.used.map((used) => used.weight)) || 1;
    const weights = new Map(mine.used.map((used) => [find(used.emoji), used.weight / most]));
    let found = search(query.value, { shown, used: (one) => weights.get(one) ?? 0, chat: settings["chat-words"] === "true" });
    const faces = kaomojiOn() ? searchKaomoji(query.value, wide() * (found.length ? 3 : 8)) : [];
    if (!found.length && !faces.length) {
      if (forgiven.text !== query.value) forgive(query.value);
      found = forgiven.emoji;
    }
    const both = [["found", "", L("Results", "Kết quả"), found], ["faces", "", "Kaomoji", faces]];
    // Somebody searching from the Kaomoji tab wants a kaomoji first.
    return (inKaomoji ? both.reverse() : both).filter(([, , , held]) => held.length);
  }
  if (inKaomoji) {
    const own = [["pins", "", L("Pinned", "Đã ghim"), kept(mine.pins).filter((one) => one.kaomoji)]];
    if (settings["show-used"] === "true") own.push(["used", "", L("Recently used", "Gần đây"), kept(mine.used.map((one) => one.emoji)).filter((one) => one.kaomoji && !isPinned(one)).slice(0, wide() * 2)]);
    return [...own.filter(([, , , held]) => held.length), ...MOODS.map(([english, vietnamese], mood) => [`mood${mood}`, "", L(english, vietnamese), KAO.filter((one) => one.kaomoji === mood + 1)])];
  }
  return emojiSections();
}

/** The person's own emoji, and then every group. */
function emojiSections() {
  const own = [["pins", "📌", L("Pinned", "Đã ghim"), kept(mine.pins).filter((one) => !one.kaomoji)]];
  if (settings["show-used"] === "true") {
    const used = kept(mine.used.map((one) => one.emoji)).filter((one) => !one.kaomoji && !isPinned(one));
    own.push(["used", "🕘", L("Recently used", "Gần đây"), used.slice(0, Number(settings["used-rows"]) * Number(settings.columns))]);
  }
  const all = GROUPS.map(([group, icon, english, vietnamese]) => [String(group), icon, L(english, vietnamese), ALL.filter((one) => one.group === group && shown(one))]);
  return [...own.filter(([, , , held]) => held.length), ...all];
}

const FACE = '-apple-system, "Hiragino Sans", system-ui, sans-serif';
const ruler = document.createElement("canvas").getContext("2d");
ruler.font = `14px ${FACE}`;

/** The size a kaomoji is drawn at: 14, or what a long one fits its cell at. */
function faceSize(text) {
  const { width } = SIZES[settings.size] ?? SIZES.medium;
  const room = (width - 24 - (wide() - 1) * 4) / wide() - 16;
  return Math.max(9, Math.min(14, Math.floor((14 * room * 2) / ruler.measureText(text).width) / 2));
}

/** The row a page on from the one chosen, `step` 1 down or -1 up; at least
 *  one row on, while there is one. */
function pageFrom(step) {
  const from = chosen();
  const page = list.clientHeight - SOFT - from.offsetHeight;
  let next = row;
  while (rows[next + step] && Math.abs(rows[next + step][0].offsetTop - from.offsetTop) <= page) next += step;
  return next === row && rows[row + step] ? row + step : next;
}

/** A button for the skin tone, as it is now: over the list, and beside
 *  People's name in it. */
function dressTone(made) {
  made.replaceChildren(make("span", { className: "hand", textContent: glyph(find("✋")) }), L("Skin tone", "Màu da"), make("span", { className: "chevron", textContent: "⌄" }));
  made.title = made.ariaLabel = L("Default skin tone", "Màu da mặc định");
  return made;
}

/** A group's name in the list, with the skin tone beside People's, whose
 *  emoji have one. */
function nameOf(group, title) {
  const named = make("h2", { textContent: title });
  if (group !== "1") return named;
  return make("div", { className: "named" }, named, dressTone(button({ className: "tone", "aria-haspopup": "true", ariaExpanded: "false" })));
}

/** Draw everything. `stay` keeps the emoji chosen, and the scroll, where they
 *  are: for a pin, a tone, a setting. Otherwise it starts on the emoji used
 *  last, pinned or not, so Return sends it again. */
function draw(stay = false) {
  unname();
  const was = stay ? chosen()?.one : null;
  const top = list.scrollTop;
  // Followed only when it was in view: somebody who has scrolled on and
  // changes the skin tone stays where they are looking.
  const inView = was && chosen().offsetTop + chosen().offsetHeight > top && chosen().offsetTop < top + list.clientHeight;
  const all = sections();
  rows = [];
  list.replaceChildren(
    ...all.map(([id, , title, held], nth) => {
      const face = Boolean(held[0].kaomoji);
      const columns = face ? wide() : Number(settings.columns);
      const grid = make("div", { className: face ? "grid faces" : "grid" });
      if (face) grid.style.setProperty("--columns", columns);
      held.forEach((one, at) => {
        if (at % columns === 0) rows.push([]);
        const cell = button({ className: face ? "emoji face" : "emoji", textContent: glyph(one), ariaLabel: names(one)[0] });
        if (face) cell.style.fontSize = `${faceSize(one.emoji)}px`;
        Object.assign(cell, { one, row: rows.length - 1, column: at % columns });
        rows.at(-1).push(cell);
        grid.append(cell);
      });
      // The first one's name is over the list already (`mark`).
      const section = make("section", {}, ...(nth ? [nameOf(id, title)] : []), grid);
      return Object.assign(section, { group: id, called: title });
    }),
  );
  if (!all.length) list.append(make("div", { className: "none" }, make("b", { textContent: L("No emoji found", "Không tìm thấy emoji") }), L("Try another word, in English or Vietnamese.", "Thử từ khác, tiếng Việt hoặc tiếng Anh.")));

  if (!query.value.trim()) {
    const tabs = [...emojiSections(), ...(kaomojiOn() ? [["kaomoji", "(^_^)", "Kaomoji"]] : [])];
    groups.replaceChildren(...tabs.map(([id, icon, title]) => {
      const tab = button({ textContent: icon, title, ariaLabel: title, onclick: () => jump(id) });
      tab.dataset.id = id;
      if (id === "kaomoji") tab.className = "face-tab";
      return tab;
    }));
  }
  query.placeholder = query.ariaLabel = L("Search emoji", "Tìm emoji");
  clear.hidden = !query.value;
  app.title = "⌘K";
  clear.ariaLabel = L("Clear search", "Xoá ô tìm");
  dressTone(tone);

  row = Math.max(0, Math.min(stay ? row : 0, rows.length - 1));
  column = Math.max(0, Math.min(stay ? column : 0, (rows[row]?.length ?? 1) - 1));
  list.scrollTop = stay ? top : 0;
  const same = was && chosen()?.one !== was && rows.flat().find((cell) => cell.one === was);
  if (same) ({ row, column } = same);
  const last = stay || query.value.trim() ? null : lastUsed();
  if (last) ({ row, column } = last);
  // A hidden page's scroll is not kept (`startOver`): `lumi:shown` does it.
  choose(Boolean(inView) || (last && !root.classList.contains("unseen")));
  mark();
}

const chosen = () => rows[row]?.[column];

/** The cell of the emoji used last, among the pinned and the used. */
function lastUsed() {
  const own = [...list.querySelectorAll("section")].filter((section) => section.group === "pins" || section.group === "used").flatMap((section) => [...section.lastChild.children]);
  for (const { emoji } of mine.used) {
    const cell = own.find((each) => each.one.emoji === emoji);
    if (cell) return cell;
  }
  return null;
}

/** To the cell of `next` nearest under or over the one chosen: rows of emoji
 *  and of kaomoji have cells of different widths. */
function toRow(next) {
  const middle = (cell) => cell.offsetLeft + cell.offsetWidth / 2;
  const from = middle(chosen());
  const cells = rows[next];
  column = cells.reduce((best, cell, at) => (Math.abs(middle(cell) - from) < Math.abs(middle(cells[best]) - from) ? at : best), 0);
  row = next;
}

function choose(scroll = true) {
  list.querySelector(".chosen")?.classList.remove("chosen");
  const cell = chosen();
  if (cell) {
    cell.classList.add("chosen");
    const top = cell.offsetTop;
    const bottom = top + cell.offsetHeight + 8;
    if (scroll && top - SOFT < list.scrollTop) list.scrollTop = top - SOFT;
    else if (scroll && bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  }
  describe();
}

/** The bar at the foot: the emoji chosen and what the keys do, or for a
 *  moment what was just done, `said`, beside the emoji it was done with,
 *  `done`. A kaomoji has no place there, so it is in the words. */
function describe(said = "", done = "") {
  details.classList.toggle("saying", Boolean(said));
  const one = chosen()?.one;
  if (!one) return details.replaceChildren();
  const face = done ? Boolean(findAny(done)?.kaomoji) : Boolean(one.kaomoji);
  const [name, other] = said ? [face && done ? `${said} ${done}` : said, ""] : names(one);
  const act = (label, keys, run) => button({ className: "act", onclick: run }, label, make("kbd", { textContent: keys }));
  details.replaceChildren(
    ...(face ? [] : [make("span", { className: "glyph", textContent: done || glyph(one) })]),
    make("div", { className: "names", role: "status" }, make("div", { textContent: name }), make("div", { textContent: other })),
    act(isPinned(one) ? L("Unpin", "Bỏ ghim") : L("Pin", "Ghim"), "⌘P", () => pin(one)),
    act(L("Copy", "Sao chép"), "⌘C", () => copy(one)),
    act(L("Insert", "Chèn"), "↵", () => insert(one)),
  );
}

function say(words, done) {
  clearTimeout(saying);
  describe(words, done);
  saying = setTimeout(() => describe(), 1400);
}

const still = matchMedia("(prefers-reduced-motion: reduce)");

/** Name the group in view over the list, and mark it in the bar: `id`, or the
 *  last whose emoji have reached the top, its own name scrolled out by then.
 *  The skin tone is beside People's here too (`nameOf`). */
function mark(id) {
  const all = [...list.querySelectorAll("section")];
  const reached = all.findLast((section) => section.lastChild.offsetTop <= list.scrollTop + SOFT * 3);
  const shown = all.find((section) => section.group === id) ?? reached ?? all[0];
  heading.hidden = !shown;
  const called = shown?.called ?? "";
  if (group.textContent !== called) {
    group.textContent = called;
    if (!still.matches && !root.classList.contains("unseen")) group.animate([{ opacity: 0, transform: "translateY(4px)" }, { opacity: 1, transform: "none" }], { duration: 180, easing: "ease-out" });
  }
  const toned = shown?.group === "1";
  tone.classList.toggle("away", !toned);
  tone.inert = !toned;
  if (query.value.trim()) id = "";
  else if (inKaomoji) id = "kaomoji";
  else if (id === undefined) id = shown?.group;
  for (const tab of groups.children) tab.setAttribute("aria-current", String(tab.dataset.id === id));
}

function jump(id) {
  place = null;
  const faces = id === "kaomoji";
  if (query.value || faces || inKaomoji) {
    query.value = "";
    inKaomoji = faces;
    draw();
  }
  if (faces) return;
  const section = [...list.querySelectorAll("section")].find((each) => each.group === id);
  if (!section) return;
  list.scrollTop = section.lastChild.offsetTop - SOFT;
  ({ row, column } = section.lastChild.firstElementChild);
  choose(false);
  mark(id);
}

/** The group after the one in view, or before it, round from the last to the
 *  first. From a search, back to the one it began in. */
function turn(step) {
  closePopups();
  if (query.value) return clearSearch();
  const all = [...groups.children];
  const at = all.findIndex((tab) => tab.getAttribute("aria-current") === "true");
  jump(all[(at + step + all.length) % all.length].dataset.id);
}

/** Draw what the search field now says. A search looks everywhere, so no
 *  group is marked while there is one; cleared, the panel is back where it
 *  began. */
function searched() {
  if (query.value.trim()) {
    place ??= { row, column, one: chosen()?.one, top: list.scrollTop };
    return draw();
  }
  draw();
  if (!place) return;
  const { one, top } = place;
  // The same cell, or, with what is pinned or used changed since, wherever
  // that emoji is now.
  const cell = rows[place.row]?.[place.column];
  const back = cell?.one === one ? cell : rows.flat().find((each) => each.one === one);
  place = null;
  if (!back) return;
  ({ row, column } = back);
  list.scrollTop = top;
  choose(false);
  mark();
}

function clearSearch() {
  query.value = "";
  searched();
}

// --- Doing ------------------------------------------------------------------

const failed = (err) => say(err instanceof Error ? err.message : String(err));

function insert(one, toned) {
  closePopups();
  // Now, and not when it is saved: the panel is put away before that, and
  // drawn then for the next opening.
  mine = { ...mine, used: useOne(mine.used, one.emoji, Math.floor(Date.now() / 1000)) };
  call("insert", { emoji: one.emoji, text: glyph(one, toned) })
    .then(() => settings.after === "keep" && say(L("Inserted", "Đã chèn"), glyph(one, toned)))
    .catch((err) => {
      failed(err);
      call("mine").then(take).catch(() => {});
    });
}

function copy(one) {
  closePopups();
  call("copy", { emoji: one.emoji, text: glyph(one) })
    .then(() => say(L("Copied", "Đã sao chép"), glyph(one)))
    .catch(failed);
}

function pin(one) {
  closePopups();
  call("pin", { emoji: one.emoji }).then(take).catch(failed);
}

function setTone(next) {
  closePopups();
  settings = { ...settings, tone: String(next) };
  draw(true);
  saveSettings({ tone: String(next) }).catch(failed);
}

/** What is pinned and used now. The list stays as it is while only the order
 *  of the used ones moved: a row that shuffles under the pointer is a wrong
 *  pick. They are in order at the next opening. */
function take(value) {
  const next = mineOf(value);
  const pinned = next.pins.join() !== mine.pins.join();
  const cleared = !next.used.length && mine.used.length;
  mine = next;
  if (pinned || cleared) draw(true);
}

// --- Popups -----------------------------------------------------------------

function closePopups() {
  tones.hidden = menu.hidden = true;
  app.ariaExpanded = "false";
  for (const each of root.querySelectorAll(".tone")) each.ariaExpanded = "false";
}

const toneButtons = (one, run, checked) =>
  [0, 1, 2, 3, 4, 5].map((each) => button({ textContent: glyph(one, each), role: "radio", ariaChecked: String(each === checked), onclick: () => run(each) }));

root.addEventListener("click", (event) => {
  const from = event.target.closest(".tone");
  if (!from) return;
  const open = tones.hidden;
  closePopups();
  if (!open) return;
  tones.replaceChildren(...toneButtons(find("✋"), setTone, Number(settings.tone)));
  tones.hidden = false;
  from.ariaExpanded = "true";
  // Under the button, or over it when People has only just come into view.
  const at = from.getBoundingClientRect();
  const below = at.bottom + 4;
  tones.style.top = `${below + tones.offsetHeight <= innerHeight - 8 ? below : at.top - tones.offsetHeight - 4}px`;
  tones.style.right = `${innerWidth - at.right}px`;
});

// Lucide's info, settings-2, text-cursor-input, copy, pin and pin-off (ISC).
const ICONS = {
  about: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  settings: '<path d="M20 7h-9"/><path d="M14 17H5"/><circle cx="17" cy="17" r="3"/><circle cx="7" cy="7" r="3"/>',
  insert: '<path d="M12 20h-1a2 2 0 0 1-2-2 2 2 0 0 1-2 2H6"/><path d="M13 8h7a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-7"/><path d="M5 16H4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h1"/><path d="M6 4h1a2 2 0 0 1 2 2 2 2 0 0 1 2-2h1"/><path d="M9 6v12"/>',
  away: '<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>',
  copy: '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  pin: '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
  unpin: '<path d="M12 17v5"/><path d="M15 9.34V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H7.89"/><path d="m2 2 20 20"/><path d="M9 9v1.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h11"/>',
};

function icon(name) {
  const drawn = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  drawn.setAttribute("viewBox", "0 0 24 24");
  drawn.setAttribute("aria-hidden", "true");
  drawn.innerHTML = ICONS[name];
  return drawn;
}

list.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  const cell = event.target.closest(".emoji");
  if (!cell) return;
  closePopups();
  ({ row, column } = cell);
  choose(false);
  const { one } = cell;
  // No shortcuts here: the bar at the foot has them, and a menu opened with
  // the pointer is read faster without.
  const item = (drawn, label, run) => button({ role: "menuitem", onclick: run }, icon(drawn), label);
  const line = () => make("div", { className: "line", role: "separator" });
  menu.replaceChildren(
    item("insert", L("Insert", "Chèn"), () => insert(one)),
    item("copy", L("Copy", "Sao chép"), () => copy(one)),
    line(),
    item(isPinned(one) ? "unpin" : "pin", isPinned(one) ? L("Unpin", "Bỏ ghim") : L("Pin", "Ghim"), () => pin(one)),
  );
  if (one.tones.length) {
    const tone = (each) => button({ role: "menuitem", textContent: glyph(one, each), onclick: () => insert(one, each) });
    menu.append(line(), make("div", { className: "label", textContent: L("Insert with skin tone", "Chèn với màu da") }), make("div", { className: "once" }, ...[0, 1, 2, 3, 4, 5].map(tone)));
  }
  menu.hidden = false;
  // From the pointer down and right; the other way where there is no room, so
  // no item is ever under the pointer as the menu opens.
  const place = (at, size, room) => (at + size + 8 <= room ? at + 1 : Math.max(8, at - size));
  menu.style.left = `${place(event.clientX, menu.offsetWidth, innerWidth)}px`;
  menu.style.top = `${place(event.clientY, menu.offsetHeight, innerHeight)}px`;
});

// The name is the app's own menu, as in the menu bar: what this is, and its
// settings.
app.addEventListener("click", () => openAppMenu());

/** Open it, or close it when it is open. `byKey` lights its first item, for
 *  Return and the arrows. */
function openAppMenu(byKey = false) {
  const open = app.ariaExpanded !== "true";
  closePopups();
  if (!open) return;
  app.setAttribute("aria-label", L("Lumi Emoji menu", "Menu Lumi Emoji"));
  const item = (drawn, label, run, keys = "") => button({ role: "menuitem", onclick: run }, icon(drawn), label, ...(keys ? [make("span", { className: "keys", textContent: keys })] : []));
  menu.replaceChildren(
    item("about", L("About Emoji Key", "Giới thiệu Emoji Key"), showAbout),
    make("div", { className: "line", role: "separator" }),
    item("settings", L("Settings…", "Cài đặt…"), openSettings, "⌘,"),
  );
  // Known a moment later: which app this is up over, to keep `:` out of it.
  call("in-front").then((front) => {
    if (!front?.on || menu.hidden || app.ariaExpanded !== "true") return;
    const label = front.out ? L(`Suggest in ${front.name}`, `Gợi ý trong ${front.name}`) : L(`Don’t suggest in ${front.name}`, `Không gợi ý trong ${front.name}`);
    const run = () => {
      closePopups();
      const said = front.out ? L(`Emoji come up as you type in ${front.name}`, `Gõ trong ${front.name} sẽ gợi ý emoji`) : L(`No emoji as you type in ${front.name}`, `Không còn gợi ý khi gõ trong ${front.name}`);
      call("inline-change", { what: "app", id: front.id, name: front.name, out: !front.out }).then(() => say(said, true)).catch(failed);
    };
    const added = item(front.out ? "insert" : "away", make("span", { className: "one", textContent: label }), run);
    menu.lastElementChild.before(added);
    menu.style.left = `${Math.max(8, at.right - menu.offsetWidth)}px`;
  }).catch(() => {});
  menu.hidden = false;
  app.ariaExpanded = "true";
  const at = app.getBoundingClientRect();
  menu.style.top = `${at.bottom + 4}px`;
  menu.style.left = `${at.right - menu.offsetWidth}px`;
  if (byKey) light(menu.querySelector("button"));
}

function openSettings() {
  closePopups();
  call("settings").catch(failed);
}

/** Light one item of the open menu, for the keys and the pointer alike, so
 *  there is never one lit by each. */
function light(item) {
  menu.querySelector(".lit")?.classList.remove("lit");
  item?.classList.add("lit");
}

menu.addEventListener("pointermove", (event) => light(event.target.closest("button")));
menu.addEventListener("pointerleave", () => light(null));

/** A key pressed with a menu open: whether it was the menu's. Down and up go
 *  through its lines, round from the last to the first; left and right along
 *  the skin tones. */
function menuKey(key) {
  const lines = [...menu.children].filter((line) => line.matches("button, .once"));
  const lit = menu.querySelector(".lit");
  const at = lines.findIndex((line) => line.contains(lit));
  if (key === "Enter" && lit) lit.click();
  else if (key === "ArrowDown" || key === "ArrowUp") {
    const step = key === "ArrowDown" ? 1 : -1;
    const next = lines[at < 0 ? (step > 0 ? 0 : lines.length - 1) : (at + step + lines.length) % lines.length];
    light(next.matches("button") ? next : next.firstElementChild);
  } else if ((key === "ArrowRight" || key === "ArrowLeft") && lit?.closest(".once")) {
    const beside = key === "ArrowRight" ? lit.nextElementSibling : lit.previousElementSibling;
    if (beside) light(beside);
  } else return key.startsWith("Arrow");
  return true;
}

// --- About -------------------------------------------------------------------

const about = $("about");
const inAbout = () => !about.inert;

/** About in the panel's place. What was there keeps its search, its scroll
 *  and its choice, and is back as it was. */
function showAbout() {
  closePopups();
  $("back").title = $("back").ariaLabel = L("Back", "Quay lại");
  $("about-name").textContent = L("About", "Giới thiệu");
  $("what").textContent = L("Find any emoji by typing what you mean", "Gõ điều bạn muốn nói, ra ngay emoji");
  $("site-word").textContent = L("Get to Know Lumi", "Tìm hiểu Lumi");
  $("thanks").textContent = L("Emoji names from Emojibase and Unicode CLDR.\nIcons from Lucide.", "Tên emoji từ Emojibase và Unicode CLDR.\nIcon từ Lucide.");
  call("version").then((version) => ($("version").textContent = `${L("Version", "Phiên bản")} ${version} · Thien Nguyen`)).catch(() => {});
  turnTo(true);
  about.focus({ preventScroll: true });
}

function leaveAbout() {
  turnTo(false);
  query.focus({ preventScroll: true });
}

function turnTo(shown) {
  root.classList.toggle("in-about", shown);
  for (const each of root.children) each.inert = (each === about) !== shown;
}

$("back").addEventListener("click", leaveAbout);
$("site").addEventListener("click", () => call("site").catch(() => {}));

// --- The pointer and the keys -----------------------------------------------

// The pointer over an emoji lights it and names it, and chooses nothing: the
// way down to Pin, Copy and Insert crosses other emoji, and what they act on
// must still be the one chosen when the pointer gets there. A click inserts
// the emoji under it; a right-click chooses it and opens its menu.
let pointed = null;
let naming = 0;
let named = false;

function name(cell) {
  if (cell === pointed) return;
  pointed = cell;
  clearTimeout(naming);
  if (!cell) return unname();
  // A moment for the first; then each at once, as the pointer moves along.
  naming = setTimeout(() => {
    const box = cell.getBoundingClientRect();
    named = true;
    showTip({ text: cell.one.kaomoji ? names(cell.one)[1] : names(cell.one)[0], x: box.left, y: box.top, width: box.width, height: box.height }).catch(() => {});
  }, named ? 0 : 400);
}

function unname() {
  clearTimeout(naming);
  pointed = null;
  if (named) hideTip().catch(() => {});
  named = false;
}

list.addEventListener("pointermove", (event) => name(menu.hidden ? event.target.closest(".emoji") : null));
list.addEventListener("pointerleave", unname);
root.addEventListener("pointerdown", unname, true);

list.addEventListener("click", (event) => {
  const cell = event.target.closest(".emoji");
  if (cell) insert(cell.one);
});

list.addEventListener("scroll", () => {
  closePopups();
  unname();
  mark();
});

root.addEventListener("pointerdown", (event) => {
  const { target } = event;
  if (target.closest(".popup")) return;
  if (!tones.hidden || !menu.hidden) {
    // As a menu does: the press outside only closes it.
    if (!target.closest(".tone, #app")) {
      closePopups();
      event.preventDefault();
      addEventListener("click", (click) => click.stopPropagation(), { capture: true, once: true });
    }
    return;
  }
  // Anything that is not a control moves the panel; the search field too,
  // while there is no text in it to select.
  if (event.button === 0 && !target.closest("button") && (target !== query || !query.value)) dragWindow().catch(() => {});
});

// The keys stay the search field's, whatever is pressed.
root.addEventListener("mousedown", (event) => {
  if (event.target !== query && !inAbout()) event.preventDefault();
});

clear.addEventListener("click", clearSearch);

query.addEventListener("input", () => {
  closePopups();
  searched();
});

addEventListener("keydown", (event) => {
  // Return and the arrows are an input method's while it is composing.
  if (event.isComposing || event.keyCode === 229) return;
  if (inAbout()) {
    const back = event.key === "Escape" || (event.metaKey && (event.key === "[" || event.key === "ArrowLeft"));
    if (back) {
      event.preventDefault();
      leaveAbout();
    }
    return;
  }
  const one = chosen()?.one;
  const run = (act) => {
    event.preventDefault();
    act();
  };
  if (event.key === "Escape") {
    return run(() => {
      if (!menu.hidden || !tones.hidden) return closePopups();
      if (!query.value) return call("close").catch(() => {});
      clearSearch();
    });
  }
  if (event.key === "Tab" && !event.metaKey && !event.ctrlKey && !event.altKey) return run(() => turn(event.shiftKey ? -1 : 1));
  if (!menu.hidden && !event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey && menuKey(event.key)) return event.preventDefault();
  const last = rows.length - 1;
  const go = (move) => {
    closePopups();
    move();
    column = Math.min(column, rows[row].length - 1);
    choose();
  };
  if (event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey) {
    // As in text: ⌘← and ⌘→ to the ends of the row, ⌘↑ and ⌘↓ to the first
    // and the last of all.
    const far = {
      ArrowLeft: () => (column = 0),
      ArrowRight: () => (column = rows[row].length - 1),
      ArrowUp: () => (row = column = 0),
      ArrowDown: () => ((row = last), (column = rows[last].length - 1)),
    }[event.key];
    if (one && far) return run(() => go(far));
    if (event.code === "KeyK") return run(() => openAppMenu(true));
    if (event.key === ",") return run(openSettings);
    if (one && event.code === "KeyP") return run(() => pin(one));
    // With text selected in the field, ⌘C is that text's.
    if (one && event.code === "KeyC" && query.selectionStart === query.selectionEnd) return run(() => copy(one));
    return;
  }
  if (!one || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  if (event.key === "Enter") return run(() => !event.repeat && insert(one));
  const move = {
    ArrowDown: () => toRow(Math.min(row + 1, last)),
    ArrowUp: () => toRow(Math.max(row - 1, 0)),
    ArrowRight: () => (column < rows[row].length - 1 ? column++ : row < last && (row++, (column = 0))),
    ArrowLeft: () => (column > 0 ? column-- : row > 0 && (row--, (column = rows[row].length - 1))),
    // fn and an arrow.
    PageDown: () => toRow(pageFrom(1)),
    PageUp: () => toRow(pageFrom(-1)),
    Home: () => (row = column = 0),
    End: () => ((row = last), (column = rows[last].length - 1)),
  }[event.key];
  if (move) run(() => go(move));
});

// --- What Lumi says ---------------------------------------------------------

function startOver() {
  // At once, with nothing moving: WebKit holds a hidden page's transitions at
  // their first frame, so one begun here would run at the next opening, and
  // About would be seen leaving a panel opened for the emoji.
  root.classList.add("unseen");
  turnTo(false);
  clearTimeout(saying);
  closePopups();
  query.value = "";
  inKaomoji = false;
  place = null;
  // A scroller moved while the panel is off screen is shown again where it was
  // scrolled to before: WebKit commits no scroll of a hidden page, and draws
  // the list as though still far down it, which is empty. Laid out anew, it
  // has no place to go back to.
  list.style.display = "none";
  void list.offsetTop;
  list.style.display = "";
  draw();
  for (const moving of root.getAnimations({ subtree: true })) moving.finish();
}

addEventListener("lumi:hidden", startOver);
addEventListener("lumi:shown", () => {
  if (root.classList.contains("unseen")) {
    root.classList.remove("unseen");
    choose();
  }
  query.focus();
});
addEventListener("lumi:keyboard", (event) => (event.detail?.held ? query.focus() : closePopups()));
addEventListener("lumi:message", (event) => {
  if (!event.detail?.pressed) return take(event.detail);
  // The shortcut, pressed in the panel (`toggle` in src/lib.rs).
  if (inAbout()) leaveAbout();
  else call("close").catch(() => {});
});
addEventListener("lumi:settings", (event) => {
  settings = settled(event.detail);
  if (!kaomojiOn()) inKaomoji = false;
  wear();
  draw(true);
});

[settings, mine] = await Promise.all([readSettings().catch(() => settings), call("mine").then(mineOf).catch(() => mine)]);
wear();
draw();
query.focus();
