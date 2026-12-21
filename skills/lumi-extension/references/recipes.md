# Recipes

Each block below was built and run against Lumi as written (an extension
with `capabilities = ["timers", "network"]`, `events = ["timer"]` and one
`[[window]]`). Copy what you need; check the docs for anything around it.

All of them use `use lumi_extension_api as lumi;` and `serde_json`.

## A command's params

Params arrive as one JSON object whose values are all strings, whatever the
field's `kind`. A field left alone arrives at its manifest `default`; one
with no default that nobody filled is absent — and `required` is asked only
of the shortcut sheet, so check the value in code too.

```rust
fn param(params: &str, name: &str) -> Option<String> {
    let object: serde_json::Value = serde_json::from_str(params).ok()?;
    object.get(name)?.as_str().map(str::to_string)
}

// in run_command:
let text = param(&params, "text").filter(|t| !t.trim().is_empty()).ok_or("Give some text to add.")?;
```

```toml
[[command]]
name = "add"
label = "Add a note"

[[command.params]]
name = "text"
label = "Note"
kind = "textarea"
required = true
```

## Keeping data between runs

Nothing in memory survives a run. `lumi::storage` keeps text by key (no
capability). Read the `rev`, hand it back to `put`, and read again on
`PutError::Conflict` — two runs may change the same key at once.

```rust
use lumi::storage::PutError;

fn load_list(key: &str) -> Result<(Vec<String>, Option<u64>), String> {
    match lumi::storage::get(key)? {
        Some(entry) => Ok((serde_json::from_str(&entry.value).map_err(|e| e.to_string())?, Some(entry.rev))),
        None => Ok((Vec::new(), None)),
    }
}

fn change_list(key: &str, change: impl Fn(&mut Vec<String>)) -> Result<Vec<String>, String> {
    for _ in 0..5 {
        let (mut list, rev) = load_list(key)?;
        change(&mut list);
        let text = serde_json::to_string(&list).map_err(|e| e.to_string())?;
        match lumi::storage::put(key, &text, rev) {
            Ok(_) => return Ok(list),
            Err(PutError::Conflict) => continue, // another run wrote first: read again
            Err(other) => return Err(other.into_message()),
        }
    }
    Err("Lumi was busy saving; try again.".to_string())
}
```

## Work on a timer

Needs `capabilities = ["timers"]` and `events = ["timer"]` under
`[extension]`, and `min-lumi-version = "1.59.0"`. Lumi keeps your timers
across restarts and updates and while you are switched off. The soonest a
timer fires, and the shortest repeat, is 30 seconds. A timer can be told
twice: remember the last `at` and skip one that is not newer. One told late
— the Mac slept, Lumi was quit — has `fired.late` set and `fired.missed`
holding the repeats folded into it: decide whether they count.
`timers::list()` entries wrap the timer: `listed.timer.name`, `listed.due`.

```rust
use lumi::timers::{Repeat, When};

fn start_ticking() -> Result<(), String> {
    // 30 seconds is the soonest and the shortest repeat Lumi allows.
    lumi::timers::set("tick", When::After(30_000), Repeat::Every(30_000))
}

fn ticking() -> Result<bool, String> {
    Ok(lumi::timers::list()?.iter().any(|listed| listed.timer.name == "tick"))
}

// in on_event:
fn on_event(name: String, payload: String) -> Result<(), String> {
    if let Some(fired) = lumi::timers::fired(&name, &payload) {
        if fired.name == "tick" {
            let last = lumi::storage::get("last-tick")?.map(|e| e.value.parse::<u64>().unwrap_or(0)).unwrap_or(0);
            if fired.at <= last {
                return Ok(());
            }
            lumi::storage::put("last-tick", &fired.at.to_string(), None).map_err(PutError::into_message)?;
            // … the tick's work …
        }
    }
    Ok(())
}
```

An error from `on_event` is shown to nobody: read it with
`lumi_extension_problems`.

## A window of your own

No capability. Files live under `ui/` in the package; `path` is relative to
it. The page has no network and its CSP forbids inline `<script>`: load a
file with `defer`. It reaches your code only through `POST /__lumi__/call`,
which arrives at `run_ui` with the window's name.

```toml
[[window]]
name = "main"
title = "Notes"
path = "index.html"
width = 360
height = 420
```

```html
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <link rel="stylesheet" href="style.css">
  <script src="app.js" defer></script>
</head>
<body>
  <form id="add"><input id="text" placeholder="A note" autofocus><button>Add</button></form>
  <ul id="notes"></ul>
</body>
</html>
```

```js
// Every request goes to run_ui as text; its answer comes back as the body.
async function call(request) {
  const answer = await fetch("/__lumi__/call", { method: "POST", body: JSON.stringify(request) });
  const body = await answer.text();
  if (!answer.ok) throw new Error(body);
  return JSON.parse(body);
}

function show(notes) {
  const list = document.getElementById("notes");
  list.replaceChildren(...notes.map((note) => Object.assign(document.createElement("li"), { textContent: note })));
}

document.getElementById("add").addEventListener("submit", async (event) => {
  event.preventDefault();
  const field = document.getElementById("text");
  if (!field.value.trim()) return;
  show(await call({ kind: "add", text: field.value }));
  field.value = "";
});

// A command changed the notes while the window was open (lumi::post).
window.addEventListener("lumi:message", async () => show(await call({ kind: "list" })));

call({ kind: "list" }).then(show);
```

```rust
// in run_ui: the page's request, your answer as the response body.
fn run_ui(_window: String, request: String) -> Result<String, String> {
    let asked: serde_json::Value = serde_json::from_str(&request).map_err(|e| e.to_string())?;
    match asked["kind"].as_str() {
        Some("list") => Ok(serde_json::to_string(&load_list("notes")?.0).map_err(|e| e.to_string())?),
        Some("add") => {
            let text = asked["text"].as_str().unwrap_or_default().to_string();
            let list = change_list("notes", |list| list.push(text.clone()))?;
            Ok(serde_json::to_string(&list).map_err(|e| e.to_string())?)
        }
        _ => Err("unknown request".to_string()),
    }
}

// a command opens it, and tells it when data changed under it:
lumi::open_window("main")?;
let _ = lumi::post("main", &serde_json::json!({ "kind": "changed" }).to_string());
```

You cannot see the window from MCP, and "no problems" does not prove the
page works: a `call` that never happens leaves nothing behind. Ask the person
to look, or check through a command what the page would have changed.

## Fetching

Needs `capabilities = ["network"]`. `Request` and `Response` are at the
crate's root. Lumi sends `User-Agent: Lumi` unless you set one, which is
enough for APIs that refuse a request with none (GitHub's, tested); `Host`
is Lumi's. Send the `Accept` the API serves, or none — an `Accept` it does
not serve is answered 415. Two failures, two sentences: `fetch` itself
failing (no network, refused address) and a status that is not `ok`.
Return them as `Err`, which the person sees.

```rust
fn fetch_text(url: &str) -> Result<String, String> {
    let answer = lumi::fetch(&lumi::Request {
        method: String::new(),
        url: url.to_string(),
        headers: vec![("Accept".to_string(), "application/json".to_string())],
        body: None,
    })
    .map_err(|why| format!("Couldn't reach the service: {why}"))?;
    if !answer.ok {
        return Err(format!("The service answered {}. Try again later.", answer.status));
    }
    Ok(answer.body)
}
```
