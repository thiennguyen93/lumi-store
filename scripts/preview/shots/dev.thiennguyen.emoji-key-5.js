(async () => {
  const frame = document.querySelector("iframe");
  const win = frame.contentWindow;
  const doc = frame.contentDocument;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 60 && !doc.querySelector(".emoji"); i++) await sleep(50);
  // People, with the menu of one of its hands open: every emoji around it, and
  // the six tones it can go in with. This hand, so that the menu stands over the
  // rude one in the row below.
  doc.querySelectorAll("#groups button")[3].click();
  await sleep(400);
  const hand = [...doc.querySelectorAll(".emoji")].filter((cell) => cell.textContent === "👌").at(-1);
  const at = hand.getBoundingClientRect();
  hand.dispatchEvent(new win.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: at.left + 10, clientY: at.bottom - 6 }));
  await sleep(300);
  return doc.querySelectorAll("#menu .once button").length === 6 ? "ok" : "the menu is not open";
})()
