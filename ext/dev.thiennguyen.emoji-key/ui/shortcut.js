// The shortcut's row on the Settings tab: the key as caps on a button that
// records another, and one status line under its name, one height whatever it
// says.
//
// The key is the `open` command's `[[shortcut]]`, kept by Lumi: read from
// `GET /__lumi__/shortcuts` (`ess`), written with `PUT`. While the recorder
// listens Lumi lets go of every global shortcut
// (`POST /__lumi__/shortcut-recording`), so any combination reaches this page;
// Lumi ends that itself when the page loses the keyboard or after 30 seconds
// (`lumi:shortcut-recording-ended`). A key somebody holds comes back as a 409
// naming them, and can be taken with "Use Anyway" unless another extension
// holds it.

// --- Keys as macOS draws them ---------------------------------------------

const MODIFIERS = { FN: "fn", CTRL: "⌃", CONTROL: "⌃", ALT: "⌥", OPTION: "⌥", SHIFT: "⇧", SUPER: "⌘", CMD: "⌘", COMMAND: "⌘", CMDORCTRL: "⌘", COMMANDORCONTROL: "⌘" };
const ORDER = ["fn", "⌃", "⌥", "⇧", "⌘"];

/** An accelerator as key caps: `Alt+Super+KeyM` (or the manifest's
 *  `alt+cmd+m`) → `["⌥", "⌘", "M"]`; a tap of modifiers, `Tap+Fn+Shift`,
 *  as its modifiers alone. */
function capsOf(accelerator) {
  const tokens = accelerator.split("+").map((token) => token.trim()).filter(Boolean);
  const tap = tokens[0]?.toUpperCase() === "TAP";
  if (tap) tokens.shift();
  const last = tap ? "" : (tokens.pop() ?? "");
  const mods = new Set(tokens.map((token) => MODIFIERS[token.toUpperCase()] ?? token));
  const caps = ORDER.filter((mod) => mods.has(mod));
  if (!last) return caps;
  const name =
    /^Key([A-Z])$/i.exec(last)?.[1]?.toUpperCase() ??
    /^Digit([0-9])$/.exec(last)?.[1] ??
    (last.toUpperCase() === "SPACE" ? "Space" : last.length === 1 ? last.toUpperCase() : last);
  return [...caps, name];
}

function glyphs(accelerator) {
  return capsOf(accelerator).join("");
}

/** The next press as a Lumi accelerator — `Alt+Super+KeyM`, the spelling
 *  Lumi's own recorder writes: modifiers in Ctrl, Alt, Shift, Super order,
 *  then the key's `code`. A letter, a digit, Space or F1–F12, what a
 *  `[[shortcut]]` may be; null for a modifier on its own or any other key. */
function acceleratorOf(event) {
  if (!/^(Key[A-Z]|Digit[0-9]|Space|F([1-9]|1[0-2]))$/.test(event.code)) return null;
  const mods = [event.ctrlKey && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift", event.metaKey && "Super"].filter(Boolean);
  return [...mods, event.code].join("+");
}

/** Whether an accelerator can be a global key: Lumi's own rule, asked here so
 *  it is said at the press. */
function canBeGlobal(accelerator) {
  return accelerator.split("+").some((part) => part === "Ctrl" || part === "Alt" || part === "Super");
}

/** Whether a key its holders hold may be taken off them with `replace`: a
 *  person's row or Lumi's own, never another extension's. */
function takeable(holders) {
  return holders.length > 0 && holders.every((holder) => holder.kind !== "extension");
}

/** A holder's field, in either spelling: Lumi up to 1.78 sends them in snake
 *  case. */
function fieldOf(holder, camel, snake) {
  const value = holder[camel] ?? holder[snake];
  return typeof value === "string" ? value : "";
}

/** Who holds a key, in words: "“Toggle Visual Studio Code”", "a shortcut
 *  in the Work profile", "Lumi's own Show Lumi", "Sticky Notes' New Note". */
function holdersText(holders) {
  const names = holders.map((holder) => {
    if (holder.kind === "shortcut") {
      if (holder.name) return `“${holder.name}”`;
      const profile = fieldOf(holder, "profileName", "profile_name");
      return profile ? `a shortcut in the ${profile} profile` : "one of your shortcuts";
    }
    if (holder.kind === "app") return `Lumi's own ${holder.label}`;
    const extension = fieldOf(holder, "extensionName", "extension_name") || "another extension";
    const command = fieldOf(holder, "commandLabel", "command_label");
    return command ? `${extension}${extension.endsWith("s") ? "'" : "'s"} ${command}` : extension;
  });
  return names.length <= 1 ? (names[0] ?? "something else") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * The row, drawn into `keys` (the button) and `status` (the line under its
 * name), in the language `L(english, vietnamese)` picks. Answers `read`, to
 * read the key again, and `draw`, for a change of language. `heard` is told
 * the key as caps, none for no key, each time the row is drawn.
 */
export function shortcutRow({ keys, status, L, heard = () => {} }) {
  const COMMAND = "open";
  const keysButton = keys;
  const statusLine = status;
  const idle = () => L("Press it again to close the panel", "Nhấn lần nữa để đóng panel");
  const SIGN = '<svg class="sign" viewBox="0 0 24 24" aria-hidden="true"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>';

  // The key as Lumi holds it: `undefined` while it is read, `null` when Lumi
  // has none for the command.
  let own;
  // Lumi's Shortcuts switch, which every global key waits on.
  let shortcutsOn = true;
  let recording = false;
  // The ask that paused Lumi's shortcuts, so ending the recording waits for it
  // rather than racing it.
  let pausing = null;
  // A key pressed that somebody holds: `{key, holders}`, offered with Use Anyway.
  let held = null;
  // Why the last press or write did not land, or "".
  let said = "";

  // --- Drawing --------------------------------------------------------------

  function drawCaps(accelerator) {
    for (const cap of capsOf(accelerator)) {
      const one = document.createElement("span");
      one.className = "cap";
      one.textContent = cap;
      keysButton.append(one);
    }
  }

  function drawAsk(words) {
    const ask = document.createElement("span");
    ask.className = "ask";
    ask.textContent = words;
    keysButton.append(ask);
  }

  function drawKeys() {
    keysButton.replaceChildren();
    keysButton.classList.toggle("recording", recording);
    keysButton.classList.toggle("held", !recording && held !== null);
    let named = "none";
    if (recording) {
      drawAsk(L("Type shortcut…", "Nhấn phím tắt…"));
      named = "recording";
    } else if (held) {
      drawCaps(held.key);
      named = glyphs(held.key);
    } else if (own?.key) {
      drawCaps(own.key);
      named = glyphs(own.key);
    } else if (own !== undefined) {
      drawAsk(L("Record Shortcut", "Ghi phím tắt"));
    }
    keysButton.setAttribute("aria-label", `${L("Open Emoji Key", "Mở Emoji Key")}: ${named}`);
  }

  /** The status line: words, dim or a warning, and at most one action after
   *  them. Text goes in as text — a holder's name is the person's own. */
  function drawStatus(words, { bad = false, action = null } = {}) {
    statusLine.replaceChildren();
    statusLine.classList.toggle("bad", bad);
    if (bad) statusLine.insertAdjacentHTML("beforeend", SIGN);
    const text = document.createElement("span");
    text.className = "said";
    text.textContent = words;
    text.title = words;
    statusLine.append(text);
    if (action) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "act";
      button.textContent = action.label;
      button.addEventListener("click", action.run);
      statusLine.append(button);
    }
  }

  function drawLine() {
    if (recording) {
      if (said) drawStatus(said, { bad: true });
      else drawStatus(L("Press the new keys, or Esc to cancel", "Nhấn tổ hợp phím mới, hoặc Esc để huỷ"));
    } else if (held) {
      const key = held.key;
      drawStatus(`${L("Already used by", "Đang được dùng bởi")} ${holdersText(held.holders)}`, { bad: true, action: { label: L("Use Anyway", "Vẫn dùng"), run: () => write(key, true) } });
    } else if (said) {
      drawStatus(said, { bad: true });
    } else if (own === undefined) {
      drawStatus(idle());
    } else if (own?.key) {
      // The key stands but does nothing while Lumi's Shortcuts are off: said
      // here, on the key, rather than left looking armed.
      if (!shortcutsOn) drawStatus(L("Shortcuts are switched off in Lumi", "Phím tắt đang tắt trong Lumi"), { bad: true });
      else drawStatus(idle(), { action: own.declared && capsOf(own.declared).join() !== capsOf(own.key).join() ? { label: L("Reset", "Đặt lại"), run: () => write(own.declared) } : null });
    } else {
      const declared = own?.declared;
      const offer = declared ? { label: `${L("Use", "Dùng")} ${glyphs(declared)}`, run: () => write(declared) } : null;
      if ((own?.state === "taken" || own?.state === "invalid") && own.reason) drawStatus(own.reason, { bad: true, action: offer });
      else drawStatus(L("No shortcut", "Chưa có phím tắt"), { action: offer });
    }
  }

  function drawShortcut() {
    drawKeys();
    drawLine();
    heard(own?.key ? capsOf(own.key) : [], own !== undefined);
  }

  // --- The key --------------------------------------------------------------

  async function readShortcut() {
    try {
      const answer = await fetch("/__lumi__/shortcuts");
      if (!answer.ok) throw new Error(await answer.text());
      const all = await answer.json();
      shortcutsOn = all.on !== false;
      own = (all.ess || []).find((one) => one.command === COMMAND) ?? null;
    } catch {
      own = null;
    }
    drawShortcut();
  }

  /** Arm `key`, or take it off whoever holds it with `replace`. */
  async function write(key, replace = false) {
    said = "";
    try {
      const answer = await fetch("/__lumi__/shortcuts", {
        method: "PUT",
        body: JSON.stringify({ command: COMMAND, key, replace }),
      });
      const body = await answer.text();
      if (answer.status === 409) {
        const refusal = JSON.parse(body);
        const holders = Array.isArray(refusal.holders) ? refusal.holders : [];
        if (takeable(holders)) {
          held = { key, holders };
        } else {
          held = null;
          said = refusal.said || `${glyphs(key)}: ${L("already used by", "đang được dùng bởi")} ${holdersText(holders)}`;
        }
      } else if (!answer.ok) {
        held = null;
        said = body || `Lumi answered ${answer.status}`;
      } else {
        own = JSON.parse(body);
        held = null;
      }
    } catch (err) {
      said = err instanceof Error ? err.message : String(err);
    }
    drawShortcut();
  }

  function startRecording() {
    if (recording) return;
    recording = true;
    held = null;
    said = "";
    drawShortcut();
    pausing = fetch("/__lumi__/shortcut-recording", { method: "POST" })
      .then(async (answer) => {
        // 404: a Lumi with no such ask; the page records as before.
        if (answer.ok || answer.status === 404 || !recording) return;
        recording = false;
        said = (await answer.text()) || `Lumi answered ${answer.status}`;
        drawShortcut();
      })
      .catch(() => {});
  }

  /** Done recording, however it ended: Lumi binds its shortcuts again —
   *  after the ask that paused them, never before it. */
  function stopRecording() {
    if (!recording) return;
    recording = false;
    const paused = pausing ?? Promise.resolve();
    pausing = null;
    void paused.then(() => fetch("/__lumi__/shortcut-recording", { method: "DELETE" })).catch(() => {});
    drawShortcut();
  }

  keysButton.addEventListener("click", () => {
    if (recording) stopRecording();
    else startRecording();
  });

  window.addEventListener(
    "keydown",
    (event) => {
      if (!recording) return;
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Escape") {
        said = "";
        stopRecording();
        return;
      }
      const got = acceleratorOf(event);
      if (!got) return; // a modifier on its own, still being held
      if (!canBeGlobal(got)) {
        said = `${glyphs(got)}: ${L("add ⌘, ⌥ or ⌃", "cần thêm ⌘, ⌥ hoặc ⌃")}`;
        drawShortcut();
        return;
      }
      said = "";
      stopRecording();
      if (got !== own?.key) void write(got);
    },
    true,
  );

  // A press anywhere else on the page ends the recording, as Lumi's own
  // recorder's does.
  document.addEventListener("pointerdown", (event) => {
    if (recording && !keysButton.contains(event.target)) stopRecording();
  });

  // Lumi ended it — the page lost the keyboard, 30 seconds passed, or Lumi's
  // own recorder started — and its shortcuts are back.
  window.addEventListener("lumi:shortcut-recording-ended", () => {
    recording = false;
    pausing = null;
    drawShortcut();
  });

  // Nothing tells a page that its key changed elsewhere, so it is read again
  // whenever the page comes back.
  window.addEventListener("focus", () => {
    if (!recording) void readShortcut();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopRecording();
    else void readShortcut();
  });

  drawShortcut();
  return { read: readShortcut, draw: drawShortcut };
}
