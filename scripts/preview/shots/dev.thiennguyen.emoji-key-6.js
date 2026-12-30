(async () => {
  const frame = document.querySelector("iframe");
  const doc = frame.contentDocument;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 60 && !doc.querySelector(".stage"); i++) await sleep(50);
  const mark = doc.querySelector(".mini .sign svg") ?? (await sleep(2600), doc.querySelector(".mini .sign svg"));
  // A note being written, with the mini panel under the word as Lumi draws it:
  // the welcome's drawing of it, holding what `:fire` finds (src/find.rs).
  const page = doc.createElement("main");
  page.className = "note";
  page.innerHTML = `
    <style>
      .note { position: relative; height: 100%; padding: 26px 32px; font-size: 17px; line-height: 34px; background: Canvas; }
      .note h2 { margin: 0 0 8px; font-size: 25px; line-height: 34px; }
      .note div.line { white-space: pre; }
      .note .typed { color: var(--accent-ink); }
      .note .caret { height: 21px; margin-left: 1px; vertical-align: -4px; animation: none; }
      .note .mini { zoom: 1.4; line-height: normal; }
    </style>
    <h2>Launch party 🎉</h2>
    <div class="line">Cake and coffee at four ☕</div>
    <div class="line">Everyone signs the card ✍️</div>
    <div class="line">And the demo was <span class="typed">:fire</span><span class="caret"></span></div>
    <div class="mini">
      <div class="of">${["🔥", "❤️‍🔥", "🧑‍🚒", "👨‍🚒", "👩‍🚒", "🚒"].map((emoji, at) => `<div class="one${at ? "" : " lit"}">${emoji}</div>`).join("")}</div>
      <div class="foot"><span class="sign"><b>Lumi</b></span><span class="called">fire</span><span class="key">⏎</span></div>
    </div>`;
  page.querySelector(".sign").prepend(mark.cloneNode(true));
  doc.body.replaceChildren(page);
  const mini = page.querySelector(".mini");
  const typed = page.querySelector(".typed");
  mini.style.setProperty("--hue", "#378add");
  mini.style.left = `${(typed.offsetLeft - 12) / 1.4}px`;
  mini.style.top = `${(typed.offsetTop + 36) / 1.4}px`;
  await sleep(300);
  return mini.offsetWidth > 200 ? "ok" : "the mini panel is not drawn";
})()
