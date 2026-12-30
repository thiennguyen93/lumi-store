// The Settings tab. Every choice is one of the manifest's `[[settings]]`,
// saved as it is made; the panel hears it as `lumi:settings`. What is pinned
// and used is the component's (`mine`).

import { call, mineOf, readSettings, saveSettings, settled } from "./bridge.js";
import { DEFAULTS, HUES, LOOKS } from "./look.js";
import { find, inTone } from "./search.js";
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
  return row(title, "", group);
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

function leftOut() {
  const chips = make("div", { className: "chips" }, ...inline.apps.map((app) =>
    make("span", { className: "chip" }, app.name || app.id, make("button", { type: "button", ariaLabel: L(`Suggest in ${app.name} again`, `Gợi ý lại trong ${app.name}`), textContent: "✕", onclick: () => change("app", { ...app, out: false }) })),
  ));
  return row(L("Not in", "Không gợi ý trong"), L("To add an app, open Emoji Key over it and press ⌘K.", "Muốn thêm app, mở Emoji Key ngay trên app đó rồi nhấn ⌘K."), ...(inline.apps.length ? [chips] : []));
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
  return [section(L("As you type", "Khi đang gõ"), ...rows)];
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
    ...asYouType(),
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
