(async () => {
  const frame = document.querySelector("iframe");
  const win = frame.contentWindow;
  const doc = frame.contentDocument;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 60 && !doc.querySelector(".emoji"); i++) await sleep(50);
  // The Kaomoji tab, with a few pinned and used (scripts/preview/dev.thiennguyen.emoji-key.json).
  doc.querySelector("#groups button:last-child").click();
  await sleep(300);
  return doc.querySelectorAll(".face").length > 100 ? "ok" : "the kaomoji are not there";
})()
