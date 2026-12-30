// The Welcome window (welcome.html): the tour an install opens (src/welcome.rs).
// Four steps and a finish, each with a stage over its words. With emoji as you
// type off there is nothing to try and nowhere for it to work, so two of the
// steps go with it.
//
// Lumi shows no suggestions in a window of its own, so the line to try is this
// page's: it draws the mini panel itself, and asks the component for the same
// emoji any app would be answered with (`try`).

import { call, mineOf, readSettings, saveSettings, settled } from "./bridge.js";
import "./drawn.js";
import { HUES } from "./look.js";
import { ALL, find, inTone, search } from "./search.js";
import { shortcutRow } from "./shortcut.js";

const page = document.getElementById("page");
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const MOST = 6;
const START = ["😂", "❤️", "👍", "😭", "🙏", "🔥"];

let settings = settled({});
let mine = mineOf(null);
let inline = null;
let from = null;
let at = 0;
// The key as caps; the manifest's until Lumi has said.
let caps = ["⌥", "⌘", "Space"];
// What went wrong last, said in place of a step's own words.
let failed = "";
let timers = [];

const L = (english, vietnamese) => (settings.language === "vi" ? vietnamese : english);
const marked = (word) => `${inline?.trigger ?? ":"}${word}`;
const named = (one) => L(one.en, one.vi);
const toned = (one) => inTone(one, Number(settings.tone));
const steps = () => (inline?.on ? [hello, tryIt, browse, places] : [hello, browse]);

function make(tag, props = {}, ...children) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) name in made ? (made[name] = value) : made.setAttribute(name, value);
  made.append(...children);
  return made;
}
function drawn(className, svg) {
  const made = make("span", { className });
  made.innerHTML = svg;
  return made;
}
const icon = (paths) => `<svg viewBox="0 0 24 24" aria-hidden="true">${paths}</svg>`;

const GLOBE = icon('<circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15 15 0 0 1 0 20 15 15 0 0 1 0-20"/>');
const KEYBOARD = icon('<rect width="20" height="16" x="2" y="4" rx="2"/><path d="M6 8h.01M10 8h.01M14 8h.01M18 8h.01M8 12h.01M12 12h.01M16 12h.01M7 16h10"/>');
const COMMAND = icon('<path d="M15 6v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3"/>');
const LENS = icon('<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>');
const CHAT = icon('<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>');
const PIN = icon('<path d="M12 17v5"/><path d="M5 17h14l-2-5V5h1V3H6v2h1v7z"/>');
const NOTE = icon('<path d="M4 4h16v16H4z"/><path d="M8 9h8M8 13h8M8 17h4"/>');
const HASH = icon('<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>');
const TALK = icon('<path d="M3 14v-2a9 9 0 0 1 18 0v2"/><path d="M3 14h4v6H5a2 2 0 0 1-2-2zM21 14h-4v6h2a2 2 0 0 0 2-2z"/>');
const MARK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path stroke-width="2.8" d="M10.59 4.81 Q12 3.4 13.41 4.81 L19.19 10.59 Q20.6 12 19.19 13.41 L13.41 19.19 Q12 20.6 10.59 19.19 L4.81 13.41 Q3.4 12 4.81 10.59 Z"/><path fill="currentColor" stroke="none" d="M13.0 7.2 L9.2 12.9 L11.5 12.9 L11.0 16.8 L14.8 11.1 L12.5 11.1 Z"/></svg>';
// icon.svg.
const LOGO = '<svg viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffd34d"/><stop offset="1" stop-color="#ff9f1c"/></linearGradient></defs><rect width="64" height="64" rx="14" fill="url(#g)"/><rect x="11" y="13" width="42" height="42" rx="11" fill="#c96a08" fill-opacity="0.55"/><rect x="11" y="9" width="42" height="41" rx="11" fill="#ffffff"/><circle cx="25" cy="25" r="3.2" fill="#7d3208"/><circle cx="39" cy="25" r="3.2" fill="#7d3208"/><path class="smile" d="M22 33c2.5 6 17.5 6 20 0" stroke="#7d3208" stroke-width="3.4"/></svg>';

function later(ms, run) {
  timers.push(setTimeout(run, ms));
}
function hush() {
  timers.forEach(clearTimeout);
  timers = [];
}

// --- Changes ----------------------------------------------------------------

/** Run `ask` and draw what stands after it, or say why it did not land. */
async function act(ask) {
  try {
    await ask();
    failed = "";
  } catch (err) {
    failed = err instanceof Error ? err.message : String(err);
  }
  draw();
}

const change = (what, more = {}) => act(async () => (inline = await call("inline-change", { what, ...more })));

const speak = (language) =>
  act(async () => {
    await saveSettings({ language });
    settings = { ...settings, language };
    shortcut.draw();
    // The Settings tabs' names.
    await call("dress");
  });

const leave = (toSettings) => act(() => call("leave", { settings: toSettings }));

// --- Pieces -----------------------------------------------------------------

const row = (mark, title, more, ...controls) =>
  make("div", { className: "row" }, drawn("mark", mark), make("div", { className: "text" }, make("b", { textContent: title }), more instanceof Node ? more : make("small", { textContent: more })), ...controls);

function radios(title, className, options, chosen, choose) {
  const group = make("div", { className: `choices ${className}`, role: "radiogroup", "aria-label": title });
  for (const [value, label] of options) {
    const on = value === chosen;
    const each = make("button", { type: "button", role: "radio", ariaChecked: String(on), tabIndex: on ? 0 : -1, textContent: label, onclick: () => on || choose(value) });
    each.dataset.focus = `${className}:${value}`;
    group.append(each);
  }
  group.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = options[(options.findIndex(([value]) => value === chosen) + step + options.length) % options.length][0];
    page.querySelector(`[data-focus="${CSS.escape(`${className}:${next}`)}"]`)?.focus();
    choose(next);
  });
  return group;
}

const app = (title, ...inside) => make("div", { className: "app" }, make("div", { className: "bar", ariaHidden: "true" }, make("i"), make("i"), make("i"), make("span", { textContent: title })), ...inside);
const bubble = (text, me) => make("div", { className: me ? "bubble me" : "bubble", textContent: text });
const caret = () => make("span", { className: "caret" });

/** Draw `rows` in the mini panel `held`, `lit` chosen, under a word that
 *  starts `along` pixels into the line. */
function fill(held, rows, lit, along, pick) {
  held.hidden = !rows.length;
  if (!rows.length) return;
  const sign = drawn("sign", MARK);
  sign.append(make("b", { textContent: "Lumi" }));
  held.style.left = `${Math.max(8, Math.min(along + 18, 400 - 246 - 8))}px`;
  held.style.setProperty("--hue", HUES[settings.highlight] ?? HUES.blue);
  held.replaceChildren(
    make("div", { className: "of" }, ...rows.map((one, n) => make("div", { className: n === lit ? "one lit" : "one", role: "option", ariaSelected: String(n === lit), ariaLabel: named(one), textContent: toned(one), onclick: () => pick?.(n) }))),
    make("div", { className: "foot" }, sign, make("span", { className: "called", textContent: named(rows[lit]) }), make("span", { className: "key", textContent: "⏎" })),
  );
}

const looked = (word) => search(word, { chat: true }).slice(0, MOST);

// --- 1. What it does --------------------------------------------------------

function hello() {
  const typed = make("span");
  const mini = make("div", { className: "mini", hidden: true });
  const chat = make("div", { className: "said-here" }, bubble(L("How did the demo go?", "Hết deadline chưa bạn ơi")));
  const line = L("so good ", "gần xong rồi ");
  const word = L("fire", "huhu");
  const rows = looked(word);
  const show = () => fill(mini, rows, 0, typed.offsetWidth - 34);
  function play() {
    if (!inline?.on) return void (typed.textContent = line);
    if (still) {
      typed.textContent = line + marked(word);
      return show();
    }
    typed.textContent = "";
    let when = 600;
    [...line + marked(word)].forEach((letter, n) => {
      when += n < line.length ? 55 : 170;
      later(when, () => {
        typed.textContent += letter;
        if (n > line.length) show();
      });
    });
    later(when + 1500, () => {
      mini.hidden = true;
      typed.textContent = line + toned(rows[0]);
    });
    later(when + 2500, () => {
      typed.textContent = "";
      chat.append(bubble(line + toned(rows[0]), true));
    });
    later(when + 4600, () => {
      chat.lastChild.remove();
      play();
    });
  }
  const rowsBelow = [row(GLOBE, L("Language", "Ngôn ngữ"), L("Search always takes both.", "Tìm emoji thì luôn nhận cả hai."), radios(L("Language", "Ngôn ngữ"), "language", [["en", "English"], ["vi", "Tiếng Việt"]], settings.language, speak))];
  if (inline) {
    const title = L("Emoji as you type", "Gợi ý emoji khi gõ");
    const flip = make("button", { type: "button", className: "switch", role: "switch", ariaChecked: String(inline.on), ariaLabel: title, onclick: () => change("on", { on: !inline.on }) });
    flip.dataset.focus = "on";
    rowsBelow.push(row(KEYBOARD, title, L(`Type ${marked("fire")} and emoji come up beside your cursor.`, `Gõ ${marked("huhu")} là emoji hiện cạnh con trỏ.`), flip));
  }
  return {
    stage: [app(L("Messages", "Tin nhắn"), chat, make("div", { className: "field" }, typed, caret()), mini)],
    title: from ? L("Emoji Key was updated", "Emoji Key có bản mới") : L("Welcome to Emoji Key", "Chào bạn, đây là Emoji Key"),
    says: from
      ? L(`From ${from}. Now just type ${marked("fire")} in any app, with no panel to open.`, `Từ bản ${from}. Giờ chỉ cần gõ ${marked("huhu")} ngay trong app, khỏi mở bảng.`)
      : L("Type what you mean, in English or Vietnamese, right where you are writing.", "Nghĩ gì gõ nấy, emoji vào ngay chỗ bạn đang gõ. Tiếng Việt hay tiếng Anh đều được."),
    rows: rowsBelow,
    play,
  };
}

// --- 2. A line to try it on -------------------------------------------------

function tryIt() {
  const mini = make("div", { className: "mini", role: "listbox", ariaLabel: L("Emoji found", "Emoji tìm được"), hidden: true });
  const chat = make("div", { className: "said-here" });
  const input = make("input", { type: "text", autocomplete: "off", spellcheck: false, autocapitalize: "off", ariaLabel: L("Try it here", "Thử ở đây"), placeholder: `${L("Type", "Gõ")} ${marked(L("fire", "huhu"))}` });
  input.setAttribute("autocorrect", "off");
  input.dataset.focus = "try";
  let rows = [];
  let lit = 0;
  let start = -1;
  // Counts the asks, so a late answer never replaces a newer one's.
  let asked = 0;

  const measure = document.createElement("canvas").getContext("2d");
  function show() {
    measure.font = getComputedStyle(input).font;
    fill(mini, rows, lit, measure.measureText(input.value.slice(0, start)).width - 4, pick);
  }
  function close() {
    asked += 1;
    rows = [];
    mini.hidden = true;
  }
  async function look() {
    const before = input.value.slice(0, input.selectionStart);
    // As Lumi has it: the trigger opens after a space, and a space ends it.
    start = before.search(/\S*$/);
    if (before[start] !== inline.trigger) return close();
    const word = before.slice(start + 1);
    const mineNow = (asked += 1);
    const used = [...mine.used.map((one) => one.emoji), ...START];
    const found = word ? await call("try", { text: word, trigger: inline.trigger }).catch(() => looked(word).map((one) => one.emoji)) : used;
    if (mineNow !== asked) return;
    rows = [...new Set(found.map(find).filter(Boolean))].slice(0, MOST);
    lit = 0;
    show();
  }
  function pick(n) {
    const after = input.value.slice(input.selectionStart);
    const kept = input.value.slice(0, start) + toned(rows[n]);
    input.value = kept + after;
    input.setSelectionRange(kept.length, kept.length);
    close();
    input.focus();
  }
  input.addEventListener("input", look);
  input.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    if (rows.length) {
      const step = event.key === "Tab" ? (event.shiftKey ? -1 : 1) : { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (step) {
        lit = (lit + step + rows.length) % rows.length;
        show();
      } else if (event.key === "Enter") pick(lit);
      else if (event.key === "Escape") close();
      else return;
      event.preventDefault();
      return;
    }
    if (event.key === "Enter" && input.value.trim()) {
      chat.append(bubble(input.value, true));
      while (chat.childElementCount > 2) chat.firstChild.remove();
      input.value = "";
    }
  });
  // The field keeps the keyboard when an emoji is clicked.
  mini.addEventListener("pointerdown", (event) => event.preventDefault());

  const words = L(["fire", ")", "redheart", "shrug"], ["huhu", ")", "chiuj", "matcuoi"]);
  const tries = make("div", { className: "tries" }, ...words.map((word) => make("button", {
    type: "button",
    textContent: marked(word),
    onclick: () => {
      hush();
      close();
      input.value = "";
      input.focus();
      [...marked(word)].forEach((letter, n) => later(still ? 0 : n * 90, () => {
        input.value += letter;
        look();
      }));
    },
  })));

  let more = L(`If you type ${inline.trigger} a lot, pick another.`, `Hay gõ dấu ${inline.trigger} thì đổi sang ký tự khác.`);
  if (inline.heldBy) {
    const mark = inline.trigger;
    more = make("small", { className: "bad" }, L(`${inline.heldBy} already uses ${mark} `, `${inline.heldBy} đang dùng ${mark} `), make("button", { type: "button", className: "link", textContent: L("Use It Here", "Lấy về đây"), onclick: () => change("trigger", { trigger: mark, takeOver: true }) }));
  }
  return {
    stage: [app(L("Try it here", "Thử ở đây"), chat, make("div", { className: "field" }, input), mini)],
    title: L("Your turn", "Tới lượt bạn"),
    says: L("Type in the box above. ← → to move, Return to choose, Esc to close.", "Gõ vào ô ở trên. ← → để chọn, Return để chèn, Esc để đóng."),
    rows: [
      row(CHAT, L("Or press one", "Hoặc bấm thử"), L("Slips and joined words are fine.", "Viết liền, gõ sai chút cũng ra."), tries),
      row(KEYBOARD, L("Starts with", "Ký tự mở"), more, radios(L("Starts with", "Ký tự mở"), "marks", inline.triggers.map((mark) => [mark, mark]), inline.trigger, (trigger) => change("trigger", { trigger }))),
    ],
    start: input,
  };
}

// --- 3. The panel -----------------------------------------------------------

// Kept between drawings: the recorder may be listening in it.
const keys = make("button", { type: "button", className: "keys" });
const status = make("div", { className: "status", "aria-live": "polite" });
const shortcut = shortcutRow({
  keys,
  status,
  L,
  heard(now, known) {
    if (!known || now.join() === caps.join()) return;
    caps = now;
    // The stage and the words name the key; the row itself stays as it is.
    if (steps()[at] === browse || at === steps().length) draw();
  },
});

function browse() {
  const held = make("div", { className: "caps" }, ...caps.map((cap) => make("kbd", { textContent: cap })));
  const typed = make("span");
  const grid = make("div", { className: "grid" });
  const panel = make("div", { className: "big away" }, make("div", { className: "search" }, drawn("lens", LENS), typed, caret()), grid);
  panel.style.setProperty("--hue", HUES[settings.highlight] ?? HUES.blue);
  const lay = (rows) => grid.replaceChildren(...rows.map((one, n) => make("span", { className: n ? "" : "lit", textContent: toned(one) })));
  const word = L("love", "tim");
  function play() {
    typed.textContent = "";
    lay(ALL.slice(0, 32));
    if (still) return panel.classList.remove("away");
    later(700, () => held.classList.add("down"));
    later(880, () => {
      held.classList.remove("down");
      panel.classList.remove("away");
    });
    [...word].forEach((letter, n) => later(2100 + n * 170, () => {
      typed.textContent += letter;
      lay(search(typed.textContent, { chat: true }).slice(0, 32));
    }));
    later(5400, () => panel.classList.add("away"));
    later(5900, play);
  }
  const key = caps.join("");
  return {
    stage: [held, panel],
    title: L("Or browse them all", "Muốn xem hết thì mở bảng"),
    says: key
      ? L(`Press ${key} in any app for every emoji, and Kaomoji too.`, `Nhấn ${key} trong bất kỳ app nào để xem toàn bộ emoji, có cả Kaomoji.`)
      : L("Record a shortcut to open every emoji, and Kaomoji too.", "Ghi một phím tắt để mở toàn bộ emoji, có cả Kaomoji."),
    rows: [
      row(COMMAND, L("Shortcut", "Phím tắt"), status, keys),
      row(PIN, L("Pin your favorites", "Ghim emoji hay dùng"), L("Right-click an emoji to pin it or change its skin tone.", "Chuột phải vào emoji để ghim hoặc đổi màu da.")),
    ],
    play,
  };
}

// --- 4. Where it works ------------------------------------------------------

function places() {
  const place = (mark, colour, name, works = true) => {
    const tile = drawn("tile", mark);
    tile.style.setProperty("--tile", colour);
    tile.append(make("span", { className: "is", textContent: works ? "✓" : "–" }));
    return make("div", { className: works ? "place" : "place not" }, tile, name);
  };
  const { browsers } = inline;
  const allow = make("button", { type: "button", textContent: browsers ? L("On", "Đã bật") : L("Turn On", "Bật"), disabled: browsers, onclick: () => change("browsers") });
  allow.dataset.focus = "browsers";
  return {
    stage: [make("div", { className: "apps", ariaHidden: "true" }, place(NOTE, "#e5a50a", L("Notes", "Ghi chú")), place(CHAT, "#2fb457", L("Messages", "Tin nhắn")), place(HASH, "#7b3f86", "Slack"), place(TALK, "#5865f2", "Discord"), place(GLOBE, "#4285f4", "Chrome", browsers))],
    title: L("Where it works", "Dùng được ở đâu"),
    says: L("In nearly every app, right away. Browsers need one press.", "Gần như app nào cũng dùng được ngay. Riêng trình duyệt cần bật một lần."),
    rows: [
      row(GLOBE, L("Chrome, Edge and the like", "Chrome, Edge và tương tự"), L("Lets Lumi see the text field in a page. Heavy pages may slow down.", "Để Lumi thấy ô đang gõ trong trang web. Trang nặng có thể chậm hơn."), allow),
      row(HASH, L("Slack and Discord", "Slack và Discord"), inline.trigger === ":" ? L("They open a list of their own at a colon too. Settings can leave them out.", "Hai app này cũng tự mở bảng riêng khi gõ dấu hai chấm. Muốn loại ra thì vào Cài đặt.") : L(`Their own list opens at a colon, yours at ${inline.trigger}.`, `Bảng riêng của hai app mở bằng dấu hai chấm, còn của bạn là ${inline.trigger}`)),
    ],
  };
}

// --- The finish -------------------------------------------------------------

function finish() {
  const logo = drawn("logo", LOGO);
  if (!still) {
    ["😂", "❤️", "🔥", "🎉", "😭", "👍", "🥰", "🙏", "🤷", "✨"].forEach((emoji, n, all) => {
      const piece = make("i", { textContent: emoji });
      const turn = (n / all.length) * 2 * Math.PI;
      piece.style.setProperty("--x", `${Math.round(Math.cos(turn) * 165)}px`);
      piece.style.setProperty("--y", `${Math.round(Math.sin(turn) * 105)}px`);
      piece.style.setProperty("--turn", `${n % 2 ? 40 : -40}deg`);
      logo.prepend(piece);
    });
  }
  const says = make("p");
  const typing = inline?.on ? [L("Type ", "Gõ "), make("kbd", { textContent: marked(L("fire", "huhu")) }), L(" anywhere", " ở bất cứ đâu")] : [];
  const key = caps.length ? [typing.length ? L(", or press ", ", hoặc nhấn ") : L("Press ", "Nhấn "), make("kbd", { textContent: caps.join("") }), L(" to see them all", " để xem hết")] : [];
  if (failed) says.append(failed);
  else if (typing.length || key.length) says.append(...typing, ...key, ".");
  says.classList.toggle("bad", Boolean(failed));
  return make(
    "main",
    { className: "finish" },
    logo,
    make("h1", { textContent: L("You’re all set 🎉", "Xong rồi đó 🎉") }),
    says,
    make("div", { className: "ends" }, make("button", { type: "button", textContent: L("Open Settings", "Mở Cài đặt"), onclick: () => leave(true) }), next(L("Done", "Xong"), () => leave(false))),
    make("button", { type: "button", className: "link", textContent: L("Take the Tour Again", "Xem lại từ đầu"), onclick: () => go(0) }),
  );
}

// --- The way through --------------------------------------------------------

function next(label, onclick) {
  const made = make("button", { type: "button", className: "next", textContent: label, onclick });
  made.dataset.focus = "next";
  return made;
}

function go(to) {
  at = to;
  failed = "";
  draw();
  // The line to try has the keyboard at once; elsewhere Return goes on.
  (page.querySelector('[data-focus="try"]') ?? page.querySelector('[data-focus="next"]')).focus({ preventScroll: true });
}

function draw() {
  hush();
  document.documentElement.lang = settings.language;
  document.title = L("Welcome to Emoji Key", "Chào mừng đến với Emoji Key");
  const focus = document.activeElement?.dataset?.focus;
  const listening = document.activeElement === keys;
  const all = steps();
  at = Math.min(at, all.length);
  if (at === all.length) {
    page.replaceChildren(finish());
  } else {
    const { stage, title, says, rows, play } = all[at]();
    page.replaceChildren(
      make("div", { className: "stage" }, ...stage),
      make("main", { className: "body" }, make("h1", { textContent: title }), make("p", { className: failed ? "bad" : "", role: failed ? "alert" : "none", textContent: failed || says }), make("div", { className: "rows" }, ...rows)),
      make(
        "footer",
        { className: "way" },
        make("span", { className: "dots", ariaHidden: "true" }, ...all.map((_, n) => make("i", { className: n === at ? "on" : "" }))),
        make("button", { type: "button", className: "link", textContent: L("Settings", "Cài đặt"), onclick: () => leave(true) }),
        make("span", { className: "space" }),
        ...(at ? [make("button", { type: "button", textContent: L("Back", "Quay lại"), onclick: () => go(at - 1) })] : []),
        next(L("Continue", "Tiếp"), () => go(at + 1)),
      ),
    );
    play?.();
  }
  if (listening) keys.focus();
  else if (focus) page.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
}

addEventListener("lumi:settings", (event) => {
  const now = settled(event.detail);
  // This page's own save, coming back.
  if (JSON.stringify(now) === JSON.stringify(settings)) return;
  settings = now;
  draw();
  shortcut.draw();
});

const [kept, why] = await Promise.all([
  readSettings().catch(() => settings),
  call("welcome").catch(() => null),
  call("mine").then((now) => (mine = mineOf(now))).catch(() => {}),
  call("inline").then((now) => (inline = now)).catch(() => {}),
]);
settings = kept;
from = why?.from ?? null;
// Just installed, it speaks the Mac's language where that is one of its two.
if (why?.fresh && settings.language === "en" && navigator.language.toLowerCase().startsWith("vi")) await speak("vi");
go(0);
shortcut.read();
