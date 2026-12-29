(async () => {
  const frame = document.querySelector("iframe");
  const win = frame.contentWindow;
  const doc = frame.contentDocument;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 60 && !doc.querySelector(".emoji"); i++) await sleep(50);
  // A laugh, as it is typed in a chat: the emoji, and the kaomoji under them.
  const query = doc.getElementById("query");
  query.value = "hihi";
  query.dispatchEvent(new win.Event("input"));
  query.focus();
  await sleep(300);
  return doc.querySelector(".chosen")?.textContent === "😁" ? "ok" : "the search found something else first";
})()
