(async () => {
  const frame = document.querySelector("iframe");
  const win = frame.contentWindow;
  const doc = frame.contentDocument;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 60 && !doc.querySelector(".emoji"); i++) await sleep(50);
  // A Vietnamese word typed without its accent.
  const query = doc.getElementById("query");
  query.value = "meo";
  query.dispatchEvent(new win.Event("input"));
  query.focus();
  await sleep(300);
  return doc.querySelector(".chosen")?.textContent === "🐱" ? "ok" : "the search found something else first";
})()
