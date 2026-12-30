//! Emoji as you type: `:huhu` in any app, and the rows Lumi draws beside the
//! caret (`lumi::suggestions`).
//!
//! The run that is told the word can read what is kept here and answer, and
//! nothing else; the one chosen is told in a run of its own, and is counted
//! there.

use lumi_extension_api as lumi;
use lumi::storage;
use lumi::suggestions::{self, App, Layout, Look, Row, Sign, Size};
use serde_json::{json, Value};

use crate::find::{self, Taste};

/// The storage key for the emoji this macOS cannot draw, as the panel found
/// (`shown` in ui/panel.js).
const UNDRAWN: &str = "undrawn";

/// The storage key that says the apps with a `:` of their own were left out
/// once: put back by the person, they stay.
const LEFT_OUT: &str = "left-out";

/// Slack and Discord open a list of their own at a colon.
const OWN_COLON: [(&str, &str); 2] = [("com.tinyspeck.slackmacgap", "Slack"), ("com.hnc.Discord", "Discord")];

/// Before anything has been used, as many as the widest mini panel holds.
const TO_START: [&str; 8] = ["😂", "❤️", "👍", "😭", "🙏", "🔥", "🥰", "🎉"];

/// `HUES` in ui/look.js.
const HUES: [(&str, &str); 6] =
    [("blue", "#378add"), ("purple", "#8e5bd9"), ("pink", "#e0559a"), ("orange", "#e8820c"), ("green", "#2fa35a"), ("gray", "#85858c")];

/// Every setting, read once. A run that is told a word has only a few calls to
/// Lumi, and a setting read by itself is one of them: read one at a time, they
/// were spent before there was one left to answer with.
struct Settings(Value);

impl Settings {
    fn read() -> Self {
        Self(lumi::settings())
    }

    fn of(&self, name: &str) -> &str {
        self.0[name].as_str().unwrap_or_default()
    }
}

/// The mini panel as the settings say.
fn look(settings: &Settings) -> Look {
    let list = settings.of("mini-layout") == "list";
    let count: u32 = settings.of("mini-count").parse().unwrap_or(6);
    let hue = settings.of("highlight");
    Look {
        layout: Some(if list { Layout::List } else { Layout::Row }),
        size: Some(match settings.of("mini-size") {
            "small" => Size::Small,
            "large" => Size::Large,
            _ => Size::Medium,
        }),
        // A list is as tall as it is long: `miniCount` in ui/look.js.
        room: count.clamp(4, if list { 6 } else { 8 }),
        // Lumi's mark, and this name beside it: `SIGN` in ui/settings.js.
        sign: Some(Sign { text: Some("Lumi Emoji Key".to_string()), icon: None, coloured: false }),
        // Under a list it says whose it is; the names are beside the emoji.
        footer: list || settings.of("mini-name") != "false",
        highlight: HUES.iter().find(|(name, _)| *name == hue).map(|(_, colour)| colour.to_string()),
    }
}

/// Newer than this, an emoji waits for the panel to say it can be drawn.
const SURELY_DRAWN: f32 = 15.0;

/// Answer the word a `suggest` run was told of.
pub fn answer(asked: &suggestions::Asked) -> Result<(), String> {
    let (mine, _) = crate::read()?;
    let undrawn = undrawn()?;
    let settings = Settings::read();
    let look = look(&settings);
    let most = look.room as usize;
    let tone: usize = settings.of("tone").parse().unwrap_or(0);
    let found = if asked.word.is_empty() {
        let used = mine.used.iter().map(|used| used.emoji.as_str());
        let pins = mine.pins.iter().map(String::as_str);
        let usual: Vec<&str> = match settings.of("mini-empty") {
            "nothing" => Vec::new(),
            "pins" => pins.collect(),
            _ => used.chain(pins).chain(TO_START).collect(),
        };
        let mut emoji: Vec<&find::Emoji> = Vec::new();
        for one in usual.into_iter().filter_map(find::named) {
            if emoji.len() < most && !emoji.iter().any(|kept| kept.emoji == one.emoji) {
                emoji.push(one);
            }
        }
        find::Found { emoji, guess: false }
    } else {
        let taste = Taste {
            chat: settings.of("chat-words") != "false",
            used: mine.shares(crate::now()),
            undrawn: undrawn.iter().map(String::as_str).collect(),
        };
        find::find(&asked.word, &asked.raw, &taste, most)
    };
    let vietnamese = settings.of("language") == "vi";
    let rows: Vec<Row> = found
        .emoji
        .iter()
        .map(|one| Row { id: one.emoji.to_string(), insert: one.in_tone(tone).to_string(), label: if vietnamese { one.vi } else { one.en }.to_string() })
        .collect();
    suggestions::answer_with(&rows, found.guess, &look)
}

fn undrawn() -> Result<Vec<String>, String> {
    let said = storage::get(UNDRAWN)?.and_then(|entry| serde_json::from_str(&entry.value).ok());
    Ok(said.unwrap_or_else(|| find::EMOJI.iter().filter(|one| one.version > SURELY_DRAWN).map(|one| one.emoji.to_string()).collect()))
}

/// The panel looked at what this macOS can draw.
pub fn keep_undrawn(emoji: &Value) -> Result<(), String> {
    let said: Vec<String> = serde_json::from_value(emoji.clone()).map_err(|err| err.to_string())?;
    let said: Vec<&str> = said.iter().filter_map(|one| find::named(one)).map(|one| one.emoji).collect();
    let kept = json!(said).to_string();
    let before = storage::get(UNDRAWN)?;
    if before.as_ref().is_some_and(|entry| entry.value == kept) {
        return Ok(());
    }
    storage::put(UNDRAWN, &kept, before.map(|entry| entry.rev)).map(|_| ()).map_err(storage::PutError::into_message)
}

/// The panel's search found nothing for `text`: names run together and slips
/// of the keys are looked for here, as they are for a word typed in an app.
pub fn forgive(text: &str) -> Result<Value, String> {
    let word: String = text.chars().filter(|c| c.is_alphanumeric()).take(48).collect();
    let taste = Taste { chat: crate::setting("chat-words") != "false", ..Taste::default() };
    Ok(json!(find::find(&word, &word, &taste, 24).emoji.iter().map(|one| one.emoji).collect::<Vec<_>>()))
}

/// Once, as this version arrives: stay out of the apps that answer a colon
/// themselves. Whatever the person leaves out or puts back later is theirs.
pub fn leave_out_once() -> Result<(), String> {
    if storage::get(LEFT_OUT)?.is_some() {
        return Ok(());
    }
    if suggestions::current()?.skipped.is_empty() {
        suggestions::set_skipped(&OWN_COLON.map(|(bundle_id, name)| App { bundle_id: bundle_id.to_string(), name: name.to_string() }))?;
    }
    storage::put(LEFT_OUT, "1", None).map(|_| ()).map_err(storage::PutError::into_message)
}

/// How it stands, for the Settings tab and the panel's menu.
pub fn standing() -> Result<Value, String> {
    let now = suggestions::current()?;
    let apps: Vec<Value> = now.skipped.iter().map(|app| json!({ "id": app.bundle_id, "name": app.name })).collect();
    Ok(json!({
        "on": now.on, "trigger": now.trigger, "triggers": now.triggers, "heldBy": now.held_by,
        "first": now.before_snippets, "apps": apps, "browsers": now.browsers,
    }))
}

/// One change from a press, and how it stands after.
pub fn change(request: &Value) -> Result<Value, String> {
    let on = |key: &str| request[key].as_bool().ok_or_else(|| format!("no {key}"));
    let text = |key: &str| request[key].as_str().unwrap_or_default();
    match text("what") {
        "on" => suggestions::set_enabled(on("on")?)?,
        "first" => suggestions::set_before_snippets(on("on")?)?,
        "trigger" => suggestions::set_trigger(text("trigger"), request["takeOver"].as_bool().unwrap_or(false))?,
        "browsers" => suggestions::allow_browsers()?,
        "app" => {
            let mut apps = suggestions::current()?.skipped;
            let app = App { bundle_id: text("id").to_string(), name: text("name").to_string() };
            apps.retain(|kept| kept.bundle_id != app.bundle_id);
            if on("out")? {
                apps.push(app);
            }
            suggestions::set_skipped(&apps)?;
        }
        other => return Err(format!("no change {other}")),
    }
    standing()
}

/// The app the panel is up over, and whether it is left out, for the panel's
/// menu.
pub fn in_front() -> Result<Value, String> {
    let Some(app) = suggestions::app_in_front()? else { return Ok(Value::Null) };
    let now = suggestions::current()?;
    let out = now.skipped.iter().any(|kept| kept.bundle_id == app.bundle_id);
    Ok(json!({ "id": app.bundle_id, "name": app.name, "out": out, "on": now.on }))
}

#[cfg(test)]
mod tests {
    /// The run that answers a word reads its settings in one call, never by
    /// the helper that spends one for each. Read off the source: nothing here
    /// can count what Lumi would.
    #[test]
    fn a_word_s_run_reads_its_settings_once() {
        let source = include_str!("inline.rs");
        let run = &source[source.find("fn look(").unwrap()..source.find("/// The panel looked at what").unwrap()];
        assert!(!run.contains("crate::setting(") && !run.contains("crate::vietnamese("), "a call for one setting");
        assert_eq!(run.matches("Settings::read()").count(), 1);
    }
}
