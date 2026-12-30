(async () => {
  const frame = document.querySelector("iframe");
  const win = frame.contentWindow;
  const doc = frame.contentDocument;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 60 && !doc.querySelector("section"); i++) await sleep(50);
  // The shortcut as Lumi sets it at install: the page reads it from Lumi, is
  // answered here, and reads it again as its window takes the keyboard.
  const fetched = win.fetch.bind(win);
  win.fetch = (url, init = {}) =>
    String(url) === "/__lumi__/shortcuts" && (init.method ?? "GET") === "GET"
      ? Promise.resolve(new win.Response(JSON.stringify({ on: true, commands: [], ess: [{ command: "open", key: "Alt+Super+Space", declared: "alt+cmd+space", state: "set" }] })))
      : fetched(url, init);
  win.dispatchEvent(new win.Event("focus"));
  await sleep(300);
  // The mini panel's part, its picture showing a word being typed.
  [...doc.querySelectorAll(".tries button")].find((word) => word.textContent === ":fire").click();
  await sleep(200);
  doc.querySelector('[data-focus="mini-layout:list"]').click();
  await sleep(200);
  const part = [...doc.querySelectorAll("section")].find((one) => one.querySelector(".preview"));
  win.scrollTo(0, part.offsetTop - 14);
  await sleep(300);
  return doc.querySelector(".mini .lit")?.textContent.startsWith("🔥") ? "ok" : "the mini panel is not drawn";
})()
