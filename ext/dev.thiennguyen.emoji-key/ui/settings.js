// The Settings tab. Every choice is one of the manifest's `[[settings]]`,
// saved as it is made; the panel hears it as `lumi:settings`. What is pinned
// and used is the component's (`mine`).

import { call, mineOf, readSettings, saveSettings, settled } from "./bridge.js";
import "./drawn.js";
import { DEFAULTS, HUES, LOOKS, MINI, miniCount } from "./look.js";
import { find, inTone, search } from "./search.js";
import { shortcutRow } from "./shortcut.js";

const page = document.getElementById("page");
const toast = document.getElementById("toast");

let settings = settled({});
let mine = mineOf(null);
// Emoji as you type: Lumi keeps these (src/inline.rs).
let inline = null;
let toasting = 0;

const L = (english, vietnamese) => (settings.language === "vi" ? vietnamese : english);

function make(tag, props = {}, ...children) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) name in made ? (made[name] = value) : made.setAttribute(name, value);
  made.append(...children);
  return made;
}

// Kept between drawings: the recorder may be listening in it.
const keys = make("button", { type: "button", className: "keys" });
const status = make("div", { className: "status", "aria-live": "polite" });
const shortcut = shortcutRow({ keys, status, L });

// --- Saving -----------------------------------------------------------------

// What the panel wears that only the component can put on it.
const WORN = ["appearance", "glass", "language"];

async function save(changed) {
  const before = settings;
  settings = { ...settings, ...changed };
  draw();
  if (Object.hasOwn(changed, "language")) shortcut.draw();
  try {
    await saveSettings(changed);
    if (WORN.some((name) => Object.hasOwn(changed, name))) await call("dress");
  } catch (err) {
    settings = before;
    draw();
    say(err instanceof Error ? err.message : String(err));
  }
}

async function put(next, said) {
  const before = mine;
  mine = next;
  draw();
  try {
    await call("put", { mine: next });
    say(said, () => put(before, ""));
  } catch (err) {
    mine = before;
    draw();
    say(err instanceof Error ? err.message : String(err));
  }
}

function say(words, undo) {
  clearTimeout(toasting);
  toast.hidden = !words;
  if (!words) return;
  toast.replaceChildren(words);
  if (undo) toast.append(make("button", { type: "button", className: "link", textContent: L("Undo", "Hoàn tác"), onclick: undo }));
  toasting = setTimeout(() => (toast.hidden = true), 5000);
}

async function change(what, more = {}, said = "") {
  const before = inline;
  // Drawn as pressed at once, for the two switches; the rest wait to hear.
  if (what === "on" || what === "first") inline = { ...inline, [what]: more.on };
  draw();
  try {
    inline = await call("inline-change", { what, ...more });
    draw();
    if (said) say(said);
  } catch (err) {
    inline = before;
    draw();
    say(err instanceof Error ? err.message : String(err));
  }
}

// --- Rows -------------------------------------------------------------------

const section = (title, ...rows) => make("section", {}, make("h2", { textContent: title }), make("div", { className: "card" }, ...rows));
const row = (title, more, ...controls) => make("div", { className: "row" }, make("div", { className: "text" }, title, ...(more ? [more instanceof Node ? more : make("small", { textContent: more })] : [])), ...controls);

/** Radio buttons, one of them the setting's value. `data-focus` finds the
 *  one pressed again once the page is drawn anew. */
function radios(name, title, className, options) {
  const group = make("div", { className, role: "radiogroup", "aria-label": title });
  for (const [value, label, props = {}] of options) {
    const on = settings[name] === value;
    const each = make("button", { type: "button", role: "radio", ariaChecked: String(on), tabIndex: on ? 0 : -1, textContent: label, onclick: () => save({ [name]: value }), ...props });
    each.dataset.focus = `${name}:${value}`;
    group.append(each);
  }
  group.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const at = options.findIndex(([value]) => value === settings[name]);
    const next = options[(at + step + options.length) % options.length][0];
    save({ [name]: next });
    page.querySelector(`[data-focus="${name}:${next}"]`)?.focus();
  });
  return group;
}

const choice = (name, title, more, ...options) => row(title, more, radios(name, title, "choices", options));

function toggle(name, title, more) {
  const on = settings[name] === "true";
  const each = make("button", { type: "button", className: "switch", role: "switch", ariaChecked: String(on), ariaLabel: title, onclick: () => save({ [name]: String(!on) }) });
  each.dataset.focus = name;
  return row(title, more, each);
}

function background() {
  const title = L("Background", "Độ đặc của nền");
  const said = make("output", { textContent: `${settings.solid}%` });
  const slider = make("input", {
    type: "range", min: "0", max: "100", step: "5", value: settings.solid, ariaLabel: title,
    oninput: () => (said.textContent = `${slider.value}%`),
    onchange: () => save({ solid: slider.value }),
  });
  slider.dataset.focus = "solid";
  return row(title, L("Higher is easier to read.", "Càng cao càng dễ đọc."), slider, said);
}

function hues() {
  const title = L("Highlight color", "Màu ô đang chọn");
  const named = { blue: ["Blue", "Xanh dương"], purple: ["Purple", "Tím"], pink: ["Pink", "Hồng"], orange: ["Orange", "Cam"], green: ["Green", "Xanh lá"], gray: ["Gray", "Xám"] };
  const group = radios("highlight", title, "hues", Object.keys(HUES).map((hue) => [hue, "", { ariaLabel: L(...named[hue]) }]));
  [...group.children].forEach((each, at) => each.style.setProperty("--hue", Object.values(HUES)[at]));
  return row(title, L("In the panel and the mini panel.", "Cho cả panel và mini panel."), group);
}

const plain = (textContent, disabled, onclick) => make("button", { type: "button", textContent, disabled, onclick });

// --- Emoji as you type ------------------------------------------------------

function flip(what, title, more) {
  const each = make("button", { type: "button", className: "switch", role: "switch", ariaChecked: String(inline[what]), ariaLabel: title, onclick: () => change(what, { on: !inline[what] }) });
  each.dataset.focus = `inline:${what}`;
  return row(title, more, each);
}

function trigger() {
  const title = L("Starts with", "Ký tự mở");
  const group = make("div", { className: "choices marks", role: "radiogroup", "aria-label": title });
  for (const mark of inline.triggers) {
    const on = mark === inline.trigger;
    const each = make("button", { type: "button", role: "radio", ariaChecked: String(on), tabIndex: on ? 0 : -1, textContent: mark, onclick: () => change("trigger", { trigger: mark }) });
    each.dataset.focus = `trigger:${mark}`;
    group.append(each);
  }
  group.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const { triggers } = inline;
    const next = triggers[(triggers.indexOf(inline.trigger) + step + triggers.length) % triggers.length];
    change("trigger", { trigger: next }).then(() => page.querySelector(`[data-focus="trigger:${CSS.escape(next)}"]`)?.focus());
  });
  return row(title, "", group);
}

/** The app's own icon, or its first letter where this Mac has no such app. */
function appIcon(app) {
  const letter = make("span", { className: "letter", ariaHidden: "true", textContent: (app.name || app.id).slice(0, 1).toUpperCase() });
  const drawn = make("img", { src: `/__lumi__/app-icon/${encodeURIComponent(app.id)}`, alt: "", draggable: false });
  drawn.onerror = () => drawn.replaceWith(letter);
  return drawn;
}

// Where the apps were scrolled to, kept between drawings.
let along = 0;

/** The apps on one line, however many: it scrolls sideways, an edge fades
 *  where there are more, and an arrow there is for a mouse that cannot. */
function strip(chips) {
  const line = make("div", { className: "chips" }, ...chips);
  const arrow = (way, label, points) => {
    const each = make("button", { type: "button", className: `more ${way < 0 ? "back" : "on"}`, tabIndex: -1, ariaLabel: label, onclick: () => line.scrollBy({ left: way * line.clientWidth * 0.8, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }) });
    each.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${points}"/></svg>`;
    return each;
  };
  const held = make("div", { className: "strip" }, line, arrow(-1, L("Earlier apps", "App phía trước"), "m15 18-6-6 6-6"), arrow(1, L("Later apps", "App phía sau"), "m9 18 6-6-6-6"));
  const mark = () => {
    if (!line.isConnected) return;
    along = line.scrollLeft;
    held.classList.toggle("before", along > 1);
    held.classList.toggle("after", along + line.clientWidth < line.scrollWidth - 1);
  };
  line.addEventListener("scroll", mark, { passive: true });
  new ResizeObserver(mark).observe(line);
  requestAnimationFrame(() => {
    line.scrollLeft = along;
    mark();
  });
  return held;
}

function leftOut() {
  const { apps } = inline;
  const chips = apps.map((app, at) => {
    const away = make("button", { type: "button", ariaLabel: L(`Suggest in ${app.name} again`, `Gợi ý lại trong ${app.name}`), textContent: "✕" });
    away.dataset.focus = `app:${app.id}`;
    // To the one that takes its place, so the next is a press away.
    away.onclick = () => {
      const next = apps[at + 1] ?? apps[at - 1];
      change("app", { ...app, out: false }).then(() => next && page.querySelector(`[data-focus="${CSS.escape(`app:${next.id}`)}"]`)?.focus());
    };
    return make("span", { className: "chip", title: app.name || app.id }, appIcon(app), make("span", { className: "of-app", textContent: app.name || app.id }), away);
  });
  return row(L("Not in", "Không gợi ý trong"), L("To add an app, open Emoji Key over it and press ⌘K.", "Muốn thêm app, mở Emoji Key ngay trên app đó rồi nhấn ⌘K."), ...(chips.length ? [strip(chips)] : []));
}

function asYouType() {
  if (!inline) return [];
  const mark = inline.trigger;
  const rows = [flip("on", L("Emoji as you type", "Gợi ý emoji khi gõ"), L(`Type ${mark}fire in any app and choose with Return.`, `Gõ ${mark}huhu trong bất kỳ app nào, Return để chọn.`))];
  if (inline.on) {
    rows.push(trigger());
    if (inline.heldBy)
      rows.push(row(L(`${inline.heldBy} already uses ${mark}`, `${inline.heldBy} đang dùng ${mark}`), L("Pick another, or use it here instead.", "Chọn ký tự khác, hoặc lấy về đây."), plain(L("Use It Here", "Lấy về"), false, () => change("trigger", { trigger: mark, takeOver: true }))));
    rows.push(
      flip("first", L("Before Snippets", "Ưu tiên hơn Snippets"), L("When a snippet matches too, show emoji first.", "Khi snippet cũng khớp, hiện emoji trước.")),
      leftOut(),
      row(
        L("Chrome, Edge and other Chromium browsers", "Chrome, Edge và trình duyệt Chromium"),
        inline.browsers ? L("Lumi can see the text field in a page.", "Lumi thấy được ô đang gõ trong trang web.") : L("Lets Lumi see the text field in a page. Heavy pages may slow down, until the browser quits.", "Để Lumi thấy ô đang gõ trong trang web. Trang nặng có thể chậm hơn, tới khi thoát trình duyệt."),
        plain(inline.browsers ? L("On", "Đã bật") : L("Turn On", "Bật"), inline.browsers, () => change("browsers")),
      ),
    );
  }
  return [section(L("As you type", "Khi đang gõ"), ...rows), ...(inline.on ? [miniPanel()] : [])];
}

// --- The mini panel ---------------------------------------------------------

// What is typed in the picture of it, and the one chosen there.
let tried = "";
let lit = 0;
const TRIES = ["", "huhu", "tim", "fire"];

/** The emoji it would show for what is tried. */
function miniRows() {
  const most = miniCount(settings);
  if (tried) return search(tried, { chat: settings["chat-words"] === "true" }).slice(0, most);
  const start = ["😂", "❤️", "👍", "😭", "🙏", "🔥", "🥰", "🎉"];
  const used = mine.used.map((one) => one.emoji);
  const shown = { used: [...used, ...mine.pins, ...start], pins: mine.pins, nothing: [] }[settings["mini-empty"]] ?? [];
  return [...new Set(shown.map(find).filter(Boolean))].slice(0, most);
}

/** A name in the room there is, going to and fro when there is not enough. */
function swung(text, moving) {
  const inner = make("span", { textContent: text });
  const outer = make("span", { className: "called" }, inner);
  if (moving)
    requestAnimationFrame(() => {
      const over = inner.scrollWidth - outer.clientWidth;
      if (over <= 0 || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      inner.style.setProperty("--to", `${-over}px`);
      inner.style.setProperty("--ms", `${Math.max(1600, Math.round(((over / 42) * 1000) / 0.76))}ms`);
      inner.className = "goes";
    });
  return outer;
}

// What the panel is signed with (`look` in src/inline.rs), and Lumi's mark.
const SIGN = "Lumi";
const MARK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.8" d="M10.59 4.81 Q12 3.4 13.41 4.81 L19.19 10.59 Q20.6 12 19.19 13.41 L13.41 19.19 Q12 20.6 10.59 19.19 L4.81 13.41 Q3.4 12 4.81 10.59 Z"/><path fill="currentColor" d="M13.0 7.2 L9.2 12.9 L11.5 12.9 L11.0 16.8 L14.8 11.1 L12.5 11.1 Z"/></svg>';

/** The mini panel over a line of text, as Lumi will draw it. */
function preview() {
  const list = settings["mini-layout"] === "list";
  const [size, glyph] = MINI[list ? "list" : "row"][settings["mini-size"]];
  const rows = miniRows();
  lit = Math.min(lit, Math.max(0, rows.length - 1));
  const name = (one) => (settings.language === "vi" ? one.vi : one.en);
  const count = miniCount(settings);
  const typed = make("span", { className: "typed", textContent: `${inline.trigger}${tried}` });
  const line = make("div", { className: "line" }, L("such a good day ", "hôm nay vui quá "), typed, make("span", { className: "caret" }));
  const panel = make("div", { className: `mini ${list ? "list" : "row-of"}`, role: "listbox", tabIndex: 0, ariaLabel: L("Preview of the mini panel", "Xem trước mini panel"), hidden: !rows.length });
  panel.dataset.focus = "mini";
  panel.style.width = `${list ? size : Math.max(120, count * size + (count - 1) * 2 + 8)}px`;
  panel.style.setProperty("--hue", HUES[settings.highlight] ?? HUES.blue);
  panel.append(make("div", { className: "of" }, ...rows.map((one, at) => {
    const each = make("div", { className: at === lit ? "one lit" : "one", role: "option", ariaSelected: String(at === lit), ariaLabel: name(one), onclick: () => light(at) }, make("span", { className: "glyph", textContent: inTone(one, Number(settings.tone)) }), ...(list ? [swung(name(one), at === lit)] : []));
    each.firstChild.style.fontSize = `${glyph}px`;
    if (!list) each.style.width = each.style.height = `${size}px`;
    return each;
  })));
  const foot = list || settings["mini-name"] === "true";
  if (foot && rows.length) {
    const sign = make("span", { className: "sign" });
    sign.innerHTML = MARK;
    // The mark alone where the name would be left too little: as Lumi has it.
    if (Number.parseInt(panel.style.width, 10) - 62 - SIGN.length * 6 >= (list ? 0 : 90)) sign.append(make("b", { textContent: SIGN }));
    if (list) sign.classList.add("alone");
    panel.append(make("div", { className: "foot" }, sign, swung(list ? "" : name(rows[lit]), !list), make("span", { className: "key", textContent: "⏎" })));
  }
  const light = (at) => {
    lit = (at + rows.length) % rows.length;
    draw();
    page.querySelector('[data-focus="mini"]')?.focus();
  };
  panel.addEventListener("keydown", (event) => {
    const step = event.key === "Tab" ? (event.shiftKey ? -1 : 1) : (list ? { ArrowDown: 1, ArrowUp: -1 } : { ArrowRight: 1, ArrowLeft: -1 })[event.key];
    // Tab goes on to the settings from the last one, as focus must.
    if (!step || (event.key === "Tab" && !rows[lit + step])) return;
    event.preventDefault();
    light(lit + step);
  });
  const tries = make("div", { className: "tries" }, L("Try", "Thử"), ...TRIES.map((word) => {
    const each = make("button", { type: "button", textContent: `${inline.trigger}${word}`, ariaPressed: String(word === tried), onclick: () => ((tried = word), (lit = 0), draw()) });
    each.dataset.focus = `try:${word}`;
    return each;
  }));
  // Under the word, and back from the edge where the panel is wide. The frame
  // is one size whatever is set, so nothing below it ever moves: a list too
  // tall for it is drawn smaller, whole.
  requestAnimationFrame(() => {
    const room = panel.parentElement?.clientWidth ?? 0;
    panel.style.left = `${Math.max(10, Math.min(typed.offsetLeft, room - panel.offsetWidth - 10))}px`;
    const tall = (panel.parentElement?.clientHeight ?? 0) - panel.offsetTop - 12;
    if (panel.offsetHeight > tall && tall > 0) panel.style.transform = `scale(${tall / panel.offsetHeight})`;
  });
  const held = make("div", { className: "preview" }, line, tries, panel);
  return held;
}

function miniPanel() {
  const list = settings["mini-layout"] === "list";
  const sizes = [["small", L("Small", "Nhỏ")], ["medium", L("Medium", "Vừa")], ["large", L("Large", "Lớn")]];
  const counts = list ? ["4", "6"] : ["4", "6", "8"];
  const made = section(
    "Mini panel",
    choice("mini-layout", L("Layout", "Kiểu"), "", ["row", L("Row", "Hàng ngang")], ["list", L("List", "Danh sách")]),
    choice("mini-size", L("Emoji size", "Cỡ emoji"), "", ...sizes),
    row(L("Emoji shown", "Số emoji"), "", counted(counts)),
    named(list),
    choice("mini-empty", L(`With only ${inline.trigger}`, `Khi chỉ gõ ${inline.trigger}`), "", ["used", L("Just used", "Vừa dùng")], ["pins", L("Pinned", "Đã ghim")], ["nothing", L("Nothing", "Không hiện")]),
  );
  made.querySelector("h2").after(preview());
  return made;
}

/** The name underneath, which a list has beside every emoji: there the switch
 *  stands on and still, and its row keeps its place. */
function named(list) {
  const made = toggle("mini-name", L("Emoji name", "Tên emoji"), list ? L("A list always shows them.", "Danh sách luôn hiện tên.") : L("The chosen one's, underneath.", "Tên của emoji đang chọn, ở dưới cùng."));
  if (list) Object.assign(made.querySelector(".switch"), { disabled: true, ariaChecked: "true" });
  return made;
}

/** The count in force lit, which in a list is six where eight is kept. */
function counted(counts) {
  const kept = settings["mini-count"];
  settings["mini-count"] = String(miniCount(settings));
  const group = radios("mini-count", L("Emoji shown", "Số emoji"), "choices", counts.map((count) => [count, count]));
  settings["mini-count"] = kept;
  return group;
}

// --- The page ---------------------------------------------------------------

function draw() {
  document.documentElement.lang = settings.language;
  const focus = document.activeElement?.dataset?.focus;
  const listening = document.activeElement === keys;
  const top = document.documentElement.scrollTop;
  const hand = find("✋");
  const uses = mine.used.length;
  const changed = LOOKS.filter((name) => settings[name] !== DEFAULTS[name]);

  page.replaceChildren(
    section(L("Shortcut", "Phím tắt"), row(L("Open Emoji Key", "Mở Emoji Key"), status, keys)),
    section(
      L("Look", "Giao diện"),
      choice("language", L("Language", "Ngôn ngữ"), L("Search always takes both.", "Ô tìm luôn nhận cả hai."), ["en", "English"], ["vi", "Tiếng Việt"]),
      choice("appearance", L("Appearance", "Sáng hay tối"), "", ["system", L("System", "Hệ thống")], ["light", L("Light", "Sáng")], ["dark", L("Dark", "Tối")]),
      choice("glass", L("Glass", "Kính"), L("How much of the apps behind shows through.", "Nhìn thấy app phía sau nhiều hay ít."), ["popover", L("Clear", "Trong")], ["sidebar", L("Frosted", "Mờ")]),
      background(),
      hues(),
    ),
    section(
      L("Layout", "Bố cục"),
      choice("size", L("Panel size", "Cỡ panel"), "", ["small", L("Small", "Nhỏ")], ["medium", L("Medium", "Vừa")], ["large", L("Large", "Lớn")]),
      choice("columns", L("Emoji in a row", "Số emoji mỗi hàng"), L("Fewer makes them bigger.", "Ít hơn thì emoji to hơn."), ["8", "8"], ["10", "10"], ["12", "12"]),
      choice("opens", L("Opens", "Vị trí mở"), L("Drag the panel to move it.", "Kéo panel để di chuyển."), ["last", L("Where I left it", "Chỗ cũ")], ["center", L("Middle", "Giữa")], ["pointer", L("Pointer", "Con trỏ")]),
      ...(settings.opens === "last"
        ? [row(L("Move back to the middle", "Đưa panel về giữa"), "", plain(L("Move", "Đưa về"), false, () => call("middle").then(() => say(L("It opens in the middle next time", "Lần sau panel mở ở giữa"))).catch((err) => say(err.message))))]
        : []),
      choice("groups", L("Category bar", "Thanh nhóm emoji"), "", ["top", L("Top", "Trên")], ["bottom", L("Bottom", "Dưới")], ["hidden", L("Hidden", "Ẩn")]),
      toggle("titles", L("Section titles", "Tên từng nhóm"), ""),
      toggle("details", L("Name and keys", "Tên emoji và phím bấm"), L("The bar at the bottom of the panel.", "Thanh dưới cùng của panel.")),
      toggle("enlarge", L("Enlarge the selected emoji", "Phóng to emoji đang chọn"), ""),
    ),
    section(
      "Emoji",
      row(
        L("Default skin tone", "Màu da mặc định"),
        L("Right-click an emoji to use another tone once.", "Chuột phải vào emoji để dùng màu khác một lần."),
        radios("tone", L("Default skin tone", "Màu da mặc định"), "tones", [0, 1, 2, 3, 4, 5].map((tone) => [String(tone), inTone(hand, tone)])),
      ),
      choice("after", L("After inserting", "Sau khi chèn"), L("Keep it open to insert several.", "Giữ mở để chèn nhiều emoji."), ["close", L("Close", "Đóng")], ["keep", L("Keep open", "Giữ mở")]),
      toggle("chat-words", L("Vietnamese chat words", "Từ hay dùng khi chat"), L("hihi finds 😁, huhu finds 😭.", "hihi ra 😁, huhu ra 😭.")),
      toggle("kaomoji", "Kaomoji", L("Faces such as (^_^) and (╥﹏╥), in a tab and in search.", "Mặt chữ như (^_^) và (╥﹏╥), trong một tab và khi tìm.")),
    ),
    ...asYouType(),
    section(
      L("Your emoji", "Emoji của bạn"),
      toggle("show-used", L("Show recently used", "Hiện mục gần đây"), ""),
      ...(settings["show-used"] === "true" ? [choice("used-rows", L("Rows of recently used", "Số hàng gần đây"), L("The most it takes up in the panel.", "Mục Gần đây dài tối đa mấy hàng trong panel."), ["1", "1"], ["2", "2"], ["3", "3"])] : []),
      row(
        L("Clear recently used", "Xoá mục gần đây"),
        uses ? L(`${uses} emoji, kept only on this Mac.`, `${uses} emoji, chỉ lưu trên máy này.`) : L("Nothing yet.", "Chưa có gì."),
        plain(L("Clear", "Xoá"), !uses, () => put({ ...mine, used: [] }, L("Recently used cleared", "Đã xoá mục gần đây"))),
      ),
    ),
    make("div", { className: "end" }, plain(L("Reset look and layout", "Đặt lại giao diện và bố cục"), !changed.length, () => {
      const before = Object.fromEntries(changed.map((name) => [name, settings[name]]));
      save(Object.fromEntries(changed.map((name) => [name, DEFAULTS[name]]))).then(() =>
        say(L("Look and layout reset", "Đã đặt lại giao diện và bố cục"), () => save(before).then(() => say(""))),
      );
    })),
  );
  document.documentElement.scrollTop = top;
  if (listening) keys.focus();
  else if (focus) page.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus();
}

addEventListener("lumi:settings", (event) => {
  const next = settled(event.detail);
  // This page's own save, coming back.
  if (JSON.stringify(next) === JSON.stringify(settings)) return;
  settings = next;
  draw();
  shortcut.draw();
});
addEventListener("lumi:message", (event) => {
  mine = mineOf(event.detail);
  draw();
});

[settings, mine, inline] = await Promise.all([readSettings().catch(() => settings), call("mine").then(mineOf).catch(() => mine), call("inline").catch(() => null)]);
draw();
shortcut.read();
// Changed from the panel's menu, by another extension, or in General: read
// again when somebody comes back to look.
addEventListener("focus", () => call("inline").then((now) => {
  if (JSON.stringify(now) === JSON.stringify(inline)) return;
  inline = now;
  draw();
}).catch(() => {}));
