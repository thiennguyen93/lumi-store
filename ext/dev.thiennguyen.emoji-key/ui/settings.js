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

function pinned() {
  const pins = mine.pins.map((emoji) => {
    const one = find(emoji);
    const shown = one ? inTone(one, Number(settings.tone)) : emoji;
    return make("button", {
      type: "button", textContent: shown, ariaLabel: `${L("Unpin", "Bỏ ghim")} ${shown}`,
      onclick: () => put({ ...mine, pins: mine.pins.filter((pin) => pin !== emoji) }, `${L("Unpinned", "Đã bỏ ghim")} ${shown}`),
    });
  });
  const more = pins.length ? L("Click one to unpin it.", "Bấm vào emoji để bỏ ghim.") : L("Press ⌘P on an emoji in the panel to pin it.", "Nhấn ⌘P trên một emoji trong panel để ghim.");
  return row(L("Pinned", "Đã ghim"), more, make("div", { className: "pins" }, ...pins));
}

const plain = (textContent, disabled, onclick) => make("button", { type: "button", textContent, disabled, onclick });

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
    section(
      L("Your emoji", "Emoji của bạn"),
      pinned(),
      toggle("show-used", L("Show frequently used", "Hiện mục hay dùng"), ""),
      ...(settings["show-used"] === "true" ? [choice("used-rows", L("Rows of frequently used", "Số hàng hay dùng"), "", ["1", "1"], ["2", "2"], ["3", "3"])] : []),
      row(
        L("Clear frequently used", "Xoá mục hay dùng"),
        uses ? L(`${uses} emoji, kept only on this Mac.`, `${uses} emoji, chỉ lưu trên máy này.`) : L("Nothing yet.", "Chưa có gì."),
        plain(L("Clear", "Xoá"), !uses, () => put({ ...mine, used: [] }, L("Frequently used cleared", "Đã xoá mục hay dùng"))),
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
  else if (focus) page.querySelector(`[data-focus="${focus}"]`)?.focus();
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

[settings, mine] = await Promise.all([readSettings().catch(() => settings), call("mine").then(mineOf).catch(() => mine)]);
draw();
shortcut.read();
