//! Emoji Key: a shortcut opens a panel of every emoji, and the one picked
//! goes in where the person is typing.
//!
//! The panel (`ui/panel.js`) holds the emoji and the search. This side does
//! what a page cannot: it opens and places the panel, writes into the app in
//! front, and keeps what is pinned and used.
//!
//! **An emoji goes in without the clipboard where it can.** Lumi writes it at
//! the caret, or over the selection when there is one. Where an app takes
//! neither, the emoji is copied and an alert says so, so a pick is never
//! lost.
//!
//! **And without the panel** (`inline`): a word typed after `:` in any app
//! brings emoji up beside the caret.

mod find;
mod inline;
mod letters;
mod mine;
mod telex;
mod welcome;

use std::time::{Duration, SystemTime, UNIX_EPOCH};

use lumi::{storage, Presence};
use lumi_extension_api as lumi;
use mine::Mine;
use serde_json::{json, Value};

const PANEL: &str = "panel";
const SETTINGS: &str = ":settings";

/// Lumi's own page, from About.
const SITE: &str = "https://lumikeys.app";

/// The storage key for what is pinned and used ([`Mine`]).
const MINE: &str = "mine";

/// The storage key for the "Opens" setting the panel was last placed by.
const PLACED: &str = "placed";

/// How long an app is given to take a typed emoji before the panel, kept
/// open, takes the keyboard back.
const SETTLE: Duration = Duration::from_millis(150);

struct EmojiKey;

impl lumi::Guest for EmojiKey {
    fn run_command(name: String, _params: String) -> Result<String, String> {
        match name.as_str() {
            "open" => toggle().map(|()| String::new()),
            other => Err(format!("no command {other}")),
        }
    }

    fn run_node(name: String, _params: String, _input: String) -> Result<String, String> {
        Err(format!("no node {name}"))
    }

    fn run_ui(window: String, request: String) -> Result<String, String> {
        if ![PANEL, SETTINGS, welcome::WELCOME].contains(&window.as_str()) {
            return Err(format!("no window {window}"));
        }
        let request: Value = serde_json::from_str(&request).map_err(|err| err.to_string())?;
        answer(&request).map(|value| value.to_string())
    }

    fn on_lifecycle(event: lumi::Lifecycle) -> Result<(), String> {
        match event {
            lumi::Lifecycle::Installed => welcome::on_install(),
            lumi::Lifecycle::Updated(from) => welcome::on_update(&from),
            lumi::Lifecycle::Uninstalling => Ok(()),
        }
    }

    fn on_event(name: String, payload: String) -> Result<(), String> {
        if let Some(asked) = lumi::suggestions::asked(&name, &payload) {
            return inline::answer(&asked);
        }
        if let Some(emoji) = lumi::suggestions::chosen(&name, &payload) {
            let emoji = mine::checked(&emoji)?.to_string();
            return change(|mine| mine.use_one(&emoji, now())).map(|_| ());
        }
        Ok(())
    }
}

lumi::register!(EmojiKey);

fn setting(name: &str) -> String {
    lumi::setting(name).unwrap_or_default()
}

fn vietnamese() -> bool {
    setting("language") == "vi"
}

/// Told to the panel when the shortcut is pressed with the person in it.
const PRESSED: &str = r#"{"pressed":true}"#;

/// The shortcut: up, or away when the person is in the panel. The page knows
/// what is showing, so it is asked: from About it goes back to the emoji, and
/// otherwise it asks to be closed.
fn toggle() -> Result<(), String> {
    match lumi::window_state(PANEL)? {
        Presence::Focused => match lumi::post(PANEL, PRESSED) {
            Ok(true) => Ok(()),
            // Nobody there to answer, such as a page still loading.
            _ => lumi::close_window(PANEL),
        },
        Presence::Up => lumi::open_window(PANEL),
        Presence::Hidden => {
            dress();
            place()?;
            lumi::open_window(PANEL)
        }
    }
}

/// The panel's glass and theme, as the settings say. Best effort: a panel on
/// the wrong glass is still the panel.
fn dress() {
    let glass = if setting("glass") == "sidebar" { "sidebar" } else { "popover" };
    let _ = lumi::set_material(PANEL, glass);
    let theme = match setting("appearance").as_str() {
        "light" => "light",
        "dark" => "dark",
        _ => "system",
    };
    let _ = lumi::set_theme(PANEL, theme);
}

/// Where the panel opens. Lumi remembers where it was dragged to, and
/// `set_position` makes it forget, so "Where I left it" sets nothing, except
/// once after another choice, to start from the middle again.
fn place() -> Result<(), String> {
    let opens = setting("opens");
    let placed = storage::get(PLACED)?;
    let before = placed.as_ref().map_or("last", |entry| entry.value.as_str());
    match opens.as_str() {
        "center" => lumi::set_position(PANEL, "center")?,
        "pointer" => lumi::set_position(PANEL, "cursor")?,
        _ if before != "last" => lumi::set_position(PANEL, "center")?,
        _ => {}
    }
    if before != opens {
        storage::put(PLACED, &opens, placed.map(|entry| entry.rev)).map_err(storage::PutError::into_message)?;
    }
    Ok(())
}

fn answer(request: &Value) -> Result<Value, String> {
    let text = |key: &str| request[key].as_str().unwrap_or_default();
    match text("kind") {
        "mine" => Ok(json!(read()?.0)),
        "insert" => {
            let (emoji, shown) = (mine::checked(text("emoji"))?, mine::checked(text("text"))?);
            pick(emoji, shown)
        }
        "copy" => {
            let (emoji, shown) = (mine::checked(text("emoji"))?, mine::checked(text("text"))?);
            lumi::set_clipboard_text(shown)?;
            change(|mine| mine.use_one(emoji, now()))
        }
        "pin" => {
            let emoji = mine::checked(text("emoji"))?;
            change(|mine| mine.toggle_pin(emoji))
        }
        // A clear, an unpin, or the undo of either: the whole list as it
        // should stand.
        "put" => {
            let put: Mine = serde_json::from_value(request["mine"].clone()).map_err(|err| err.to_string())?;
            let put = put.cleaned();
            change(|mine| *mine = put.clone())
        }
        // The Settings tab changed something the panel wears.
        "dress" => {
            dress();
            label_tabs();
            Ok(Value::Null)
        }
        // Emoji as you type.
        "inline" => inline::standing(),
        "inline-change" => inline::change(request),
        "in-front" => inline::in_front(),
        "undrawn" => inline::keep_undrawn(&request["emoji"]).map(|()| Value::Null),
        "try" => Ok(inline::tried(text("text"), text("trigger"))),
        "forgive" => inline::forgive(text("text")),
        // The Welcome window.
        "welcome" => welcome::why(),
        "leave" => welcome::leave(request["settings"].as_bool().unwrap_or(false)),
        "middle" => lumi::set_position(PANEL, "center").map(|()| Value::Null),
        "settings" => {
            lumi::close_window(PANEL)?;
            lumi::open_settings().map(|()| Value::Null)
        }
        // About, in the panel.
        "version" => Ok(json!(env!("CARGO_PKG_VERSION"))),
        "site" => {
            lumi::close_window(PANEL)?;
            lumi::open_url(SITE).map(|()| Value::Null)
        }
        "close" => lumi::close_window(PANEL).map(|()| Value::Null),
        other => Err(format!("no request {other}")),
    }
}

/// The tabs' names in the language chosen; the manifest's in English.
fn label_tabs() {
    let vi = vietnamese();
    for (tab, label) in [(SETTINGS, "Cài đặt"), (":about", "Giới thiệu"), (":changelog", "Nhật ký thay đổi")] {
        let _ = lumi::set_tab_label(tab, vi.then_some(label));
    }
}

/// Put `shown` where the person is typing and count it as a use of `emoji`.
fn pick(emoji: &str, shown: &str) -> Result<Value, String> {
    let keep = setting("after") == "keep";
    if keep {
        // Pinned, the panel hands the keyboard over and stays up.
        lumi::set_pinned(PANEL, true)?;
    }
    let written = write(shown);
    if written.is_err() {
        lumi::set_clipboard_text(shown)?;
        let said = if vietnamese() { format!("Đã sao chép {shown}. Nhấn ⌘V để dán.") } else { format!("Copied {shown}. Press ⌘V to paste it.") };
        lumi::alert(&said)?;
    }
    if keep {
        if written.is_ok() {
            std::thread::sleep(SETTLE);
            lumi::open_window(PANEL)?;
            lumi::set_pinned(PANEL, false)?;
        } else {
            lumi::close_window(PANEL)?;
        }
    }
    change(|mine| mine.use_one(emoji, now()))
}

/// At the caret, or over what is selected: Lumi refuses the first where there
/// is a selection, so that one is asked for by its text.
fn write(text: &str) -> Result<(), String> {
    let refused = match lumi::insert_at_caret(text) {
        Ok(_) => return Ok(()),
        Err(refused) => refused,
    };
    if !refused.contains("something is selected") {
        return Err(refused);
    }
    let selected = lumi::selection()?.text;
    if selected.is_empty() {
        return Err(refused);
    }
    lumi::replace_selection(&selected, text).map(|_| ())
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |since| since.as_secs())
}

/// What is pinned and used, and the revision it was read at. A value that
/// does not read is an empty one: the next change writes a good one.
fn read() -> Result<(Mine, Option<u64>), String> {
    Ok(match storage::get(MINE)? {
        Some(entry) => (serde_json::from_str(&entry.value).unwrap_or_default(), Some(entry.rev)),
        None => (Mine::default(), None),
    })
}

/// Change what is kept, and tell both pages. Read again and made again when
/// another run wrote in between.
fn change(make: impl Fn(&mut Mine)) -> Result<Value, String> {
    for _ in 0..4 {
        let (mut mine, rev) = read()?;
        make(&mut mine);
        let kept = serde_json::to_string(&mine).map_err(|err| err.to_string())?;
        match storage::put(MINE, &kept, rev) {
            Ok(_) => {
                for page in [PANEL, SETTINGS] {
                    let _ = lumi::post(page, &kept);
                }
                return Ok(json!(mine));
            }
            Err(storage::PutError::Conflict) => continue,
            Err(other) => return Err(other.into_message()),
        }
    }
    Err("Emoji Key could not save that. Try again.".to_string())
}
