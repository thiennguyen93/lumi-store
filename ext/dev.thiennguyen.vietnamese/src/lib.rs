// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Thien Nguyen

//! Lumi Gõ tiếng Việt: Telex and VNI in every app, on Lumi's `text-input`
//! primitive, with Gõ Nhanh's core as the engine.
//!
//! **Every key's run is fresh.** Lumi tells `on_event("text-input", …)` the
//! keys of the word so far and nothing survives a run, so [`respond`] replays
//! the whole word through a new engine and answers the last key with what it
//! made of it — delete so many characters, type this. A word ends at a space
//! or punctuation (`commit`), which keeps the replay to one word.
//!
//! **What came before the word is replayed first.** Lumi tells the words this
//! extension committed since the caret last moved, and a Return when it moved
//! by one (`text_input::before`, Lumi 1.68.0), and they go through the engine
//! ahead of the word, their answers dropped: that is how it knows a sentence
//! just ended, and capitalizes the next one's first letter when
//! `autoCapitalize` is on — Gõ Nhanh's own behaviour, after `.`, `!` or `?`
//! and a Space, or a Return.
//!
//! **The engine works by key, the payload is by character.** Gõ Nhanh reads
//! macOS keycodes and Shift, the way a key tap sees them; Lumi tells each
//! key's character on the person's layout. So [`physical`] maps the character
//! back to the key a US layout types it with — which also makes the engine
//! follow the layout the person types on, rather than the key's position. A
//! character no Latin key types (⌥-letters, anything outside ASCII) ends the
//! word as typed.
//!
//! **The switch, per app.** Lumi keeps one switch (`text_input::enabled`);
//! this extension remembers it for each app, and apart for the terminal
//! inside one (`focus-area`), in its own
//! storage, and moves it when the person switches app. The run that sees keys
//! is sealed — it may read its settings and answer, nothing else — so the
//! keys never reach that storage.

use gonhanh_core::data::keys as kc;
use gonhanh_core::engine::Engine;
use lumi_extension_api::{self as lumi, focus_area, menu, menu_bar_item, text_input, Guest, Lifecycle};

mod welcome;

/// The engine's settings, read from the extension's settings object.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Settings {
    pub vni: bool,
    pub modern_tone: bool,
    pub esc_restore: bool,
    pub english_restore: bool,
    pub auto_capitalize: bool,
}

impl Settings {
    /// From the settings object Lumi hands a run: strings, as every setting is.
    pub fn from_json(settings: &serde_json::Value) -> Self {
        Settings {
            vni: settings.get("method").and_then(|value| value.as_str()) == Some("vni"),
            modern_tone: flag(settings, "modernTone", true),
            esc_restore: flag(settings, "escRestore", true),
            english_restore: flag(settings, "englishRestore", false),
            auto_capitalize: flag(settings, "autoCapitalize", false),
        }
    }
}

/// One switch from the settings object: on unless it says `"false"`, and its
/// manifest default where it says nothing.
fn flag(settings: &serde_json::Value, name: &str, default: bool) -> bool {
    settings.get(name).and_then(|value| value.as_str()).map_or(default, |value| value != "false")
}

/// The answer to the last of `keys`, the keys of the word so far — or `None`,
/// which lets the key type itself. `before` is what Lumi told came before the
/// word (`text_input::before`), replayed ahead of it with nothing answered
/// for it; a key of it no Latin key types ended its word as typed, and is
/// left out.
pub fn respond(before: &[text_input::Key], keys: &[text_input::Key], settings: Settings) -> Option<text_input::Edit> {
    let mut engine = Engine::new();
    engine.set_method(if settings.vni { 1 } else { 0 });
    engine.set_modern_tone(settings.modern_tone);
    engine.set_esc_restore(settings.esc_restore);
    engine.set_english_auto_restore(settings.english_restore);
    engine.set_auto_capitalize(settings.auto_capitalize);

    for key in before {
        if let Some((code, caps, shift)) = physical(key) {
            engine.on_key_ext(code, caps, false, shift);
        }
    }
    let (last, earlier) = keys.split_last()?;
    for key in earlier {
        let (code, caps, shift) = physical(key)?;
        engine.on_key_ext(code, caps, false, shift);
    }
    let Some((code, caps, shift)) = physical(last) else {
        // A character no Latin key types: the word ends here, as typed.
        return Some(edit(0, &last.text, true));
    };
    let result = engine.on_key_ext(code, caps, false, shift);
    let boundary = code == kc::SPACE || code == kc::ESC || kc::is_break_ext(code, shift);
    if result.action != 1 {
        // Nothing to change: the key types itself, and a boundary ends the
        // word so the next one replays alone.
        return boundary.then(|| edit(0, &last.text, true));
    }
    let count = usize::from(result.count).min(result.chars.len());
    let mut insert: String = result.chars[..count].iter().filter_map(|&unit| char::from_u32(unit)).collect();
    // Gõ Nhanh's own apps type a punctuation key after the replacement unless
    // the engine consumed it; the edit has to say so itself.
    let consumed = result.flags & 0x01 != 0;
    if kc::is_break_ext(code, shift) && code != kc::SPACE && code != kc::ESC && !consumed {
        insert.push_str(&last.text);
    }
    Some(edit(u32::from(result.backspace), &insert, boundary))
}

fn edit(delete_before: u32, insert: &str, commit: bool) -> text_input::Edit {
    text_input::Edit { delete_before, delete_after: 0, insert: insert.to_string(), commit }
}

/// The macOS keycode, Caps and Shift a key-tap engine expects for a key,
/// from the character it typed — as a US layout types it.
pub fn physical(key: &text_input::Key) -> Option<(u16, bool, bool)> {
    match key.code.as_str() {
        "Backspace" => return Some((kc::DELETE, false, false)),
        "Escape" => return Some((kc::ESC, false, false)),
        // Only ever in what came before the word: Lumi tells a Return there.
        "Enter" => return Some((kc::RETURN, false, false)),
        "NumpadEnter" => return Some((kc::ENTER, false, false)),
        _ => {}
    }
    let mut characters = key.text.chars();
    let character = characters.next()?;
    if characters.next().is_some() {
        return None;
    }
    if character.is_ascii_alphabetic() {
        const LETTERS: [u16; 26] = [
            kc::A, kc::B, kc::C, kc::D, kc::E, kc::F, kc::G, kc::H, kc::I, kc::J, kc::K, kc::L, kc::M,
            kc::N, kc::O, kc::P, kc::Q, kc::R, kc::S, kc::T, kc::U, kc::V, kc::W, kc::X, kc::Y, kc::Z,
        ];
        let at = usize::from(character.to_ascii_lowercase() as u8 - b'a');
        let upper = character.is_ascii_uppercase();
        return Some((*LETTERS.get(at)?, upper, upper));
    }
    const DIGITS: [u16; 10] = [kc::N0, kc::N1, kc::N2, kc::N3, kc::N4, kc::N5, kc::N6, kc::N7, kc::N8, kc::N9];
    let (code, shift) = match character {
        '0'..='9' => (*DIGITS.get(usize::from(character as u8 - b'0'))?, false),
        ')' => (kc::N0, true),
        '!' => (kc::N1, true),
        '@' => (kc::N2, true),
        '#' => (kc::N3, true),
        '$' => (kc::N4, true),
        '%' => (kc::N5, true),
        '^' => (kc::N6, true),
        '&' => (kc::N7, true),
        '*' => (kc::N8, true),
        '(' => (kc::N9, true),
        ' ' => (kc::SPACE, false),
        '.' => (kc::DOT, false),
        '>' => (kc::DOT, true),
        ',' => (kc::COMMA, false),
        '<' => (kc::COMMA, true),
        '/' => (kc::SLASH, false),
        '?' => (kc::SLASH, true),
        ';' => (kc::SEMICOLON, false),
        ':' => (kc::SEMICOLON, true),
        '\'' => (kc::QUOTE, false),
        '"' => (kc::QUOTE, true),
        '[' => (kc::LBRACKET, false),
        '{' => (kc::LBRACKET, true),
        ']' => (kc::RBRACKET, false),
        '}' => (kc::RBRACKET, true),
        '\\' => (kc::BACKSLASH, false),
        '|' => (kc::BACKSLASH, true),
        '-' => (kc::MINUS, false),
        '_' => (kc::MINUS, true),
        '=' => (kc::EQUAL, false),
        '+' => (kc::EQUAL, true),
        '`' => (kc::BACKQUOTE, false),
        '~' => (kc::BACKQUOTE, true),
        _ => return None,
    };
    Some((code, shift, shift))
}

/// The storage key holding, per app, whether typing was left on there.
const APPS: &str = "apps";
/// The storage key holding the app last in front.
const FRONT: &str = "front";
/// The storage key holding that app's name, for the popover's "remembered
/// for" line.
const FRONT_NAME: &str = "front-name";
/// The storage key holding the name of each app in [`APPS`], by id — for the
/// popover's per-app tile, which draws those apps' icons and names them to
/// VoiceOver and in a tooltip. Written for an app only once the switch is
/// remembered there, never for every app that comes forward: the apps
/// somebody moves between are a diary, and these are the ones they asked to
/// have kept.
const APP_NAMES: &str = "app-names";

/// The app last in front, as `focus-area` last told it.
fn front() -> Option<String> {
    lumi::storage::get(FRONT).ok().flatten().map(|entry| entry.value).filter(|id| !id.is_empty())
}

/// Its name, as `focus-area` last told it.
fn front_name() -> Option<String> {
    lumi::storage::get(FRONT_NAME).ok().flatten().map(|entry| entry.value).filter(|name| !name.is_empty())
}

/// The storage key holding the place inside that app the keyboard is in, by
/// the manifest's name for it (`[[focus-area]]`), or nothing for the rest of
/// the app.
const FRONT_AREA: &str = "front-area";
/// The storage key holding, per app and then per place in it, whether typing
/// was left on there. Beside [`APPS`] rather than in it, so what an earlier
/// version kept is read as it was, and the popover goes on listing apps.
const AREAS: &str = "areas";

/// The storage key holding where the switch stood as the keyboard went into a
/// place, `"true"` or `"false"`, for leaving it again ([`on_arrival`]).
const BEFORE_AREA: &str = "before-area";

/// Where the switch goes as the keyboard arrives somewhere: to what is
/// remembered there, or — out of a place, to somewhere nothing is remembered
/// for — back to `before`, where it stood as the keyboard went in. What was
/// switched in a terminal is the terminal's, and must not follow the person
/// into an app they never switched in. `None` leaves the switch alone, as
/// going from one such app to another always has.
pub fn on_arrival(remembered: Option<bool>, out_of_place: bool, before: Option<bool>) -> Option<bool> {
    remembered.or(before.filter(|_| out_of_place))
}

/// The place the keyboard is in, as `focus-area` last told it.
fn front_area() -> Option<String> {
    lumi::storage::get(FRONT_AREA).ok().flatten().map(|entry| entry.value).filter(|area| !area.is_empty())
}

/// What is remembered where the keyboard is: the place's own, or the app's
/// where the place has none — so a terminal nobody has switched in goes as
/// its app does — or `None` where neither was ever switched.
pub fn remembered_at(
    apps: &serde_json::Map<String, serde_json::Value>,
    areas: &serde_json::Map<String, serde_json::Value>,
    app: &str,
    area: Option<&str>,
) -> Option<bool> {
    area.and_then(|area| areas.get(app)?.get(area)?.as_bool())
        .or_else(|| apps.get(app).and_then(serde_json::Value::as_bool))
}

/// Remember the switch moved to `on` where the keyboard is. In a place, only
/// the place is: an app nothing is remembered for keeps what the switch was
/// before, or the move would follow the person out of the place into an app
/// with nothing to go back to.
pub fn remember_at(
    apps: &mut serde_json::Map<String, serde_json::Value>,
    areas: &mut serde_json::Map<String, serde_json::Value>,
    app: &str,
    area: Option<&str>,
    on: bool,
) {
    let Some(area) = area else {
        apps.insert(app.to_string(), serde_json::Value::Bool(on));
        return;
    };
    let kept = areas.entry(app).or_insert_with(|| serde_json::json!({}));
    if !kept.is_object() {
        *kept = serde_json::json!({});
    }
    kept[area] = serde_json::Value::Bool(on);
    apps.entry(app).or_insert(serde_json::Value::Bool(!on));
}

/// A JSON object kept under `key`, or an empty one.
fn stored_map(key: &str) -> serde_json::Map<String, serde_json::Value> {
    lumi::storage::get(key)
        .ok()
        .flatten()
        .and_then(|entry| serde_json::from_str::<serde_json::Value>(&entry.value).ok())
        .and_then(|value| value.as_object().cloned())
        .unwrap_or_default()
}

/// Keep `map` under `key`, over whatever revision is there.
fn store_map(key: &str, map: serde_json::Map<String, serde_json::Value>) -> Result<(), String> {
    let rev = lumi::storage::get(key)?.map(|entry| entry.rev);
    lumi::storage::put(key, &serde_json::Value::Object(map).to_string(), rev)
        .map(|_| ())
        .map_err(lumi::storage::PutError::into_message)
}

/// What the person left the switch at in each app.
fn remembered() -> serde_json::Map<String, serde_json::Value> {
    stored_map(APPS)
}

/// Keep `name` for `app`, unless it is kept already — so an app remembered
/// before names were kept is named the next time it comes forward.
fn name_app(app: &str, name: Option<String>) -> Result<(), String> {
    let Some(name) = name.filter(|name| !name.is_empty()) else {
        return Ok(());
    };
    let mut names = stored_map(APP_NAMES);
    if names.get(app).and_then(serde_json::Value::as_str) == Some(name.as_str()) {
        return Ok(());
    }
    names.insert(app.to_string(), serde_json::Value::String(name));
    store_map(APP_NAMES, names)
}

fn per_app() -> bool {
    lumi::setting("perApp").as_deref() != Some("false")
}

/// Remember the switch for where the keyboard is ([`remember_at`]).
fn remember(on: bool) -> Result<(), String> {
    let Some(app) = front() else {
        return Ok(());
    };
    let (mut apps, mut areas, area) = (remembered(), stored_map(AREAS), front_area());
    remember_at(&mut apps, &mut areas, &app, area.as_deref(), on);
    store_map(APPS, apps)?;
    if area.is_some() {
        store_map(AREAS, areas)?;
    }
    name_app(&app, front_name())
}

/// The other apps the switch is remembered at `on` for, as `(id, name)` by
/// name — the popover's per-app tile shows them, beside a switch already
/// naming the app in front, which is left out. An app remembered before
/// names were kept goes by its id until it comes forward again.
pub fn alike(
    on: bool,
    apps: &serde_json::Map<String, serde_json::Value>,
    names: &serde_json::Map<String, serde_json::Value>,
    front: Option<&str>,
) -> Vec<(String, String)> {
    let mut alike: Vec<(String, String)> = apps
        .iter()
        .filter(|(id, left)| left.as_bool() == Some(on) && Some(id.as_str()) != front)
        .map(|(id, _)| {
            let name = names.get(id).and_then(serde_json::Value::as_str).unwrap_or(id);
            (id.clone(), name.to_string())
        })
        .collect();
    alike.sort_by_cached_key(|(id, name)| (name.to_lowercase(), id.clone()));
    alike
}

/// The menu row's words in the display language the person chose
/// (`language`): Vietnamese unless it says English, as the Settings tab reads
/// it.
pub fn menu_label(language: Option<&str>) -> &'static str {
    match language {
        Some("en") => "Vietnamese typing",
        _ => "Gõ tiếng Việt",
    }
}

/// The menu a right-click on the V or E opens — VoiceOver's way in, the
/// popover being the click's ([`popover_state`]): the switch, the typing method, the engine's
/// switches, the extension's own Settings… and, last, Quit — which switches
/// the extension off in Lumi (`lumi::switch_off`), not Lumi. The method and
/// the switches are the Settings tab's own rows, put where a press reaches
/// them, as UniKey's, EVKey's and Gõ Nhanh's menus put theirs; a press saves
/// the setting as the tab would (`lumi::set_setting`). Lumi's own heading and
/// Settings row are left out (`menu-bar-item-heading`,
/// `menu-bar-item-settings`): these say both. Every word in the display
/// language: Vietnamese unless it says English, as the Settings tab reads it.
pub fn menu_entries(on: bool, settings: &serde_json::Value) -> Vec<menu::Entry> {
    let language = settings.get("language").and_then(|value| value.as_str());
    let words = |vi: &'static str, en: &'static str| if language == Some("en") { en } else { vi };
    let vni = Settings::from_json(settings).vni;
    let mut entries = vec![menu::Entry::check(TOGGLE_ROW, menu_label(language), on), menu::Entry::separator("s1")];
    for (value, label) in METHODS {
        entries.push(menu::Entry::check(&format!("{METHOD_ROW}{value}"), label, vni == (value == "vni")));
    }
    entries.push(menu::Entry::separator("s2"));
    for (setting, default, vi, en) in OPTIONS {
        entries.push(menu::Entry::check(&format!("{OPTION_ROW}{setting}"), words(vi, en), flag(settings, setting, default)));
    }
    entries.push(menu::Entry::separator("s3"));
    entries.push(menu::Entry::item(SETTINGS_ROW, words("Cài đặt…", "Settings…")).icon(SETTINGS_ICON));
    entries.push(menu::Entry::separator("s4"));
    entries.push(menu::Entry::item(QUIT_ROW, words("Thoát", "Quit")).icon(QUIT_ICON));
    entries
}

/// The typing methods, by the `method` setting's value, as the Settings tab
/// names them.
const METHODS: [(&str, &str); 2] = [("telex", "Telex"), ("vni", "VNI")];

/// The engine's switches the menu holds: the setting, its manifest default,
/// and its words — the Settings tab's own.
const OPTIONS: [(&str, bool, &str, &str); 5] = [
    ("modernTone", true, "Đặt dấu kiểu mới", "Place tone marks the modern way"),
    ("escRestore", true, "Esc trả lại phím đã gõ", "Escape gives back the keys"),
    ("englishRestore", false, "Giữ nguyên từ tiếng Anh", "Keep English words as typed"),
    ("autoCapitalize", false, "Tự viết hoa đầu câu", "Capitalize sentences"),
    ("perApp", true, "Nhớ bật hay tắt cho từng ứng dụng", "Remember on or off for each app"),
];

/// The menu row ids a press comes back with: a method's row is
/// `method:<value>`, a switch's `option:<setting>`.
const TOGGLE_ROW: &str = "toggle";
const METHOD_ROW: &str = "method:";
const OPTION_ROW: &str = "option:";
const SETTINGS_ROW: &str = "settings";
const QUIT_ROW: &str = "quit";

/// The glyphs beside the last two rows, from Lumi's Lucide set: the gear and
/// the power button Lumi's own menu draws beside its Settings… and Quit Lumi,
/// so the rows read as the ones they stand in for.
const SETTINGS_ICON: &str = "settings";
const QUIT_ICON: &str = "power";

/// The popover a click on the V or E opens, under it (`[[window]] popover`,
/// `position = "menu-bar-item"`) — the menu above answers a right-click, and
/// VoiceOver, which presses the item rather than clicking it.
const POPOVER: &str = "popover";

/// What the popover shows, as JSON its page reads (popover.js): the switch,
/// the typing method, the five switches by setting, the app the switch is
/// remembered for and the other apps it is remembered alike for ([`alike`],
/// `{id, name}` each) — both only while it is remembered per app — and the
/// display language. Every value read as the menu reads it
/// ([`menu_entries`]), so the two never disagree.
pub fn popover_state(
    on: bool,
    settings: &serde_json::Value,
    app: Option<&str>,
    alike: &[(String, String)],
) -> serde_json::Value {
    let options: serde_json::Map<String, serde_json::Value> = OPTIONS
        .iter()
        .map(|(setting, default, ..)| (setting.to_string(), serde_json::Value::Bool(flag(settings, setting, *default))))
        .collect();
    let english = settings.get("language").and_then(|value| value.as_str()) == Some("en");
    let per_app = flag(settings, "perApp", true);
    let alike: Vec<serde_json::Value> = alike
        .iter()
        .filter(|_| per_app)
        .map(|(id, name)| serde_json::json!({ "id": id, "name": name }))
        .collect();
    serde_json::json!({
        "v": 1,
        "on": on,
        "method": if Settings::from_json(settings).vni { "vni" } else { "telex" },
        "options": options,
        "app": app.filter(|_| per_app),
        "alike": alike,
        "language": if english { "en" } else { "vi" },
    })
}

/// [`popover_state`] as it stands: the switch, the settings and the apps
/// remembered, read now.
fn popover_now(on: bool, settings: &serde_json::Value) -> serde_json::Value {
    let alike = alike(on, &remembered(), &stored_map(APP_NAMES), front().as_deref());
    let mut state = popover_state(on, settings, front_name().as_deref(), &alike);
    // The page words it: "Nhớ riêng cho terminal trong Code".
    state["area"] = match front_area() {
        Some(area) if !state["app"].is_null() => area.into(),
        _ => serde_json::Value::Null,
    };
    state
}

/// A request from the popover's page: `"state"` for what to show, `"close"`
/// for its Escape, or the id of the menu row it stands for — carried out as
/// a press on that row ([`pressed`]) — answered with what to show next.
fn popover_request(request: &str) -> Result<String, String> {
    match request {
        "state" => {}
        "close" => return lumi::close_window(POPOVER).map(|()| String::new()),
        id => pressed(id)?,
    }
    Ok(popover_now(text_input::enabled()?, &lumi::settings()).to_string())
}

/// What a press on a row of that menu does, read against the settings it was
/// drawn from.
#[derive(Debug, PartialEq, Eq)]
pub enum Press {
    Toggle,
    /// Save `method` as this value.
    Method(&'static str),
    /// Save this switch as the other of what its tick showed.
    Option { setting: &'static str, on: bool },
    Settings,
    Quit,
}

/// The press on row `id`, or `None` for a row this build does not draw.
pub fn press_of(id: &str, settings: &serde_json::Value) -> Option<Press> {
    if let Some(value) = id.strip_prefix(METHOD_ROW) {
        return METHODS.iter().find(|(known, _)| *known == value).map(|(known, _)| Press::Method(known));
    }
    if let Some(name) = id.strip_prefix(OPTION_ROW) {
        return OPTIONS
            .iter()
            .find(|(setting, ..)| *setting == name)
            .map(|(setting, default, ..)| Press::Option { setting, on: !flag(settings, setting, *default) });
    }
    match id {
        TOGGLE_ROW => Some(Press::Toggle),
        SETTINGS_ROW => Some(Press::Settings),
        QUIT_ROW => Some(Press::Quit),
        _ => None,
    }
}

/// Carry out a press on the menu, and draw it again where a setting moved —
/// Lumi rebuilt it before telling the press, so a tick shows what is saved,
/// never what was clicked.
fn pressed(id: &str) -> Result<(), String> {
    match press_of(id, &lumi::settings()).ok_or_else(|| format!("no menu row {id}"))? {
        Press::Toggle => toggle(),
        Press::Method(value) => lumi::set_setting("method", value).and_then(|()| draw_menu()),
        Press::Option { setting, on } => {
            lumi::set_setting(setting, if on { "true" } else { "false" }).and_then(|()| draw_menu())
        }
        Press::Settings => lumi::open_settings(),
        // Off in Lumi, as the switch under Extensions would put it: the item
        // and the typing go, and nothing of this runs until the person
        // switches it on again there.
        Press::Quit => lumi::switch_off(),
    }
}

/// The first version with an item of its own in the menu bar.
const FIRST_WITH_ITEM: (u64, u64, u64) = (0, 1, 1);

/// Whether `version` drew no item of its own, so its rows lived in Lumi's
/// menu bar menu. Its rows leave that menu once the V or E holds them —
/// the same switch twice over is one too many — through Lumi's own switch
/// for them (`menu::set_shown`), moved once: at install, and on the update
/// from such a version. Never on a later update, so rows the person put back
/// from the Permissions sheet stay where they put them. A version that does
/// not read as three numbers is left alone.
fn drew_no_item(version: &str) -> bool {
    let mut parts = version.split('.').map(|part| part.parse::<u64>().ok());
    match (parts.next().flatten(), parts.next().flatten(), parts.next().flatten(), parts.next()) {
        (Some(major), Some(minor), Some(patch), None) => (major, minor, patch) < FIRST_WITH_ITEM,
        _ => false,
    }
}

/// The `menuBarIcon` setting: how the V and E are drawn.
const MENU_BAR_ICON: &str = "menuBarIcon";

/// The menu bar item's icon: V while typing is on, E while it is off — the
/// letters every Vietnamese input method shows — shipped under `ui/` and
/// drawn by Lumi in the menu bar's ink. Drawn as the `menuBarIcon` setting
/// says: the bare letter (`"letter"`, the default, and what anything this
/// build does not know reads as), the letter in a key drawn as its border
/// (`"outlined"`), or a key with the letter cut out (`"boxed"`, the only
/// icon before 0.1.17). V and E of one look are one size, so a switch
/// between them never moves the items beside them.
pub fn menu_bar_icon(on: bool, settings: &serde_json::Value) -> &'static str {
    match (settings.get(MENU_BAR_ICON).and_then(|value| value.as_str()), on) {
        (Some("boxed"), true) => "menu-bar-v.svg",
        (Some("boxed"), false) => "menu-bar-e.svg",
        (Some("outlined"), true) => "menu-bar-v-outlined.svg",
        (Some("outlined"), false) => "menu-bar-e-outlined.svg",
        (_, true) => "menu-bar-v-letter.svg",
        (_, false) => "menu-bar-e-letter.svg",
    }
}

/// What a pointer resting on the item reads, in the display language.
pub fn menu_bar_tooltip(on: bool, language: Option<&str>) -> &'static str {
    match (language, on) {
        (Some("en"), true) => "Vietnamese typing is on",
        (Some("en"), false) => "Vietnamese typing is off",
        (_, true) => "Gõ tiếng Việt: đang bật",
        (_, false) => "Gõ tiếng Việt: đang tắt",
    }
}

/// The one row in Lumi's menu bar menu — whether typing is on, and the way to
/// switch it — and the item of the extension's own in the menu bar, which
/// shows the same at a glance and opens a menu holding that row. Drawn
/// together, wherever the switch or the language may have moved; Lumi keeps
/// both, and the same item again is no change.
///
/// The item first: it is what the person watches. Setting the rows has Lumi
/// build its whole menu again on the main thread, and the post to the
/// popover asks that thread whether the popover is up — drawn last, the V
/// or E waited behind both.
fn draw_menu() -> Result<(), String> {
    let on = text_input::enabled()?;
    let settings = lumi::settings();
    draw_item(on, &settings)?;
    // `set_rows`, not `set`: only it draws a row's icon.
    menu::set_rows(&menu_entries(on, &settings))?;
    // The popover, when it is up, shows the same; `false` when it is not.
    let _ = lumi::post(POPOVER, &popover_now(on, &settings).to_string());
    // And the extension's page, whose typing row and Menu bar icon choices
    // show the V or E the menu bar shows; `false` when it is not up, which
    // asks again on load.
    let _ = lumi::post(SETTINGS_TAB, &typing_said(on).to_string());
    Ok(())
}

/// The extension's whole page (`[layout] mode = "page"`, ui/settings.html),
/// as `lumi::post` and `run_ui` name it.
pub const SETTINGS_TAB: &str = ":layout";

/// What the page sends (`POST /__lumi__/call`) to learn whether typing is
/// on, as it loads and as it comes back into view.
const TYPING_ASKED: &str = "typing";

/// What the page sends when its typing row is pressed: the switch moved as
/// the shortcut moves it ([`toggle`]), answered with what stands.
const TOGGLE_ASKED: &str = "toggle";

/// Whether typing is on, as the Settings tab is told it: answered to
/// [`TYPING_ASKED`] and posted whenever the V or E is drawn again, so its
/// Menu bar icon choices draw the letter the menu bar shows.
pub fn typing_said(on: bool) -> serde_json::Value {
    serde_json::json!({ "v": 1, "typing": on })
}

/// The V or E in the menu bar, and its tooltip, for typing `on`.
fn draw_item(on: bool, settings: &serde_json::Value) -> Result<(), String> {
    let language = settings.get("language").and_then(|value| value.as_str());
    menu_bar_item::set(&menu_bar_item::Item::icon(menu_bar_icon(on, settings)).tooltip(menu_bar_tooltip(on, language)))
}

/// The look the popover is drawn in, by the `popoverAppearance` setting:
/// `"light"`, `"dark"`, or `"system"` — Lumi's Appearance, as every other
/// window — for that or anything this build does not know.
pub fn popover_appearance(settings: &serde_json::Value) -> &'static str {
    match settings.get("popoverAppearance").and_then(|value| value.as_str()) {
        Some("light") => "light",
        Some("dark") => "dark",
        _ => "system",
    }
}

/// Put the popover in the look its setting names (`lumi::set_theme`), at
/// once if it is up. Lumi keeps the choice, a restart included, so it is
/// asked only where the setting may have moved: installing or updating, and
/// the Settings tab saving it.
fn apply_appearance() -> Result<(), String> {
    lumi::set_theme(POPOVER, popover_appearance(&lumi::settings()))
}

/// What the Settings tab sends after it saves the popover's appearance.
const APPEARANCE_CHANGED: &str = "appearance";

/// What the Settings tab sends after it saves the menu bar icon's look
/// (`menuBarIcon`): nothing tells a component its settings changed, and Lumi
/// draws the item it last stored until somebody sets it again, so the page
/// asks for the V or E to be drawn in the new look.
const ICON_CHANGED: &str = "icon";

/// What the page sends (`POST /__lumi__/call`) after it saves a new display
/// language. Nothing tells a component its settings changed, and the menu
/// row is drawn from the stored tree until somebody draws it again, so the
/// page asks for it to be drawn in the new language.
const LANGUAGE_CHANGED: &str = "language";

/// What the acknowledgements sheet sends when the person presses one of its
/// links, and where each leads: the typing engine's repository — "Powered
/// by the Gõ Nhanh engine", with a link to it, is the credit its author
/// asked for — and the projects the engine's word list comes from. The
/// store page and the developer's site are Lumi's About's, in ⋯. The sheet
/// may not leave its own files, so the component opens the address in the
/// browser — a press, which costs no capability — and only these addresses,
/// never one a page names.
const ABOUT_LINKS: [(&str, &str); 3] = [
    ("engine", "https://github.com/khaphanspace/gonhanh.org"),
    ("hunspell", "https://github.com/1ec5/hunspell-vi"),
    ("aspell", "https://ftp.gnu.org/gnu/aspell/dict/vi/"),
];

/// The window a link of [`ABOUT_LINKS`] may be asked from: the
/// acknowledgements sheet the page opens (`[[sheet]]` notices).
const ABOUT_WINDOWS: [&str; 1] = [":sheet:notices"];

/// Where an acknowledgements link leads, by the word the page
/// sends.
fn about_link(request: &str) -> Option<&'static str> {
    ABOUT_LINKS.iter().find(|(word, _)| *word == request).map(|(_, url)| *url)
}

/// The person switching typing on or off — a shortcut, the command, the menu
/// row or the popover — remembered for the app in front, and heard when they
/// asked to.
///
/// **Drawn before it is done.** The V or E changes first, the moment the run
/// begins, then the switch moves: the icon is what the person watches, and
/// drawn last it came after the app's memory was written, the sound and Lumi
/// building its menu again — the first sound in a launch alone once took
/// half a second. Should the switch refuse, what stands is drawn again.
fn toggle() -> Result<(), String> {
    let on = !text_input::enabled()?;
    let settings = lumi::settings();
    draw_item(on, &settings)?;
    if let Err(refused) = text_input::set_enabled(on) {
        let _ = draw_menu();
        return Err(refused);
    }
    if flag(&settings, SWITCH_SOUND, false) {
        switch_sound(on);
    }
    if per_app() {
        remember(on)?;
    }
    draw_menu()
}

/// The keyboard moved to another app, or in or out of a terminal inside one:
/// the switch goes to what is remembered there.
///
/// The switch — and its V or E — first, before anything is written down, as
/// a press moves it ([`toggle`]): the icon is what the person watches, and
/// the next key may already be on its way.
///
/// An app that does not say where the keyboard is (`read` false) is taken as
/// a whole, which is what was remembered before there were places; it is told
/// again if the app answers later.
fn moved(focus: focus_area::Focus) -> Result<(), String> {
    let id = focus.app.unwrap_or_default();
    let app_name = focus.name.unwrap_or_default();
    let on = text_input::enabled()?;
    let left = front_area();
    let (remembered_there, on_there) = if per_app() {
        let there = remembered_at(&remembered(), &stored_map(AREAS), &id, focus.area.as_deref());
        let before = lumi::storage::get(BEFORE_AREA)?.and_then(|entry| entry.value.parse().ok());
        (there.is_some(), on_arrival(there, left.is_some(), before))
    } else {
        (false, None)
    };
    let drawn = on_there.is_some_and(|there| there != on);
    if drawn {
        draw_item(!on, &lumi::settings())?;
        text_input::set_enabled(!on)?;
    }
    // From one place straight into another, in another app, it still stands
    // where it did before the first.
    if left.is_none() && focus.area.is_some() {
        keep(BEFORE_AREA, if on { "true" } else { "false" })?;
    }
    let arrived = front().unwrap_or_default() != id;
    keep(FRONT_AREA, focus.area.as_deref().unwrap_or_default())?;
    keep(FRONT, &id)?;
    keep(FRONT_NAME, &app_name)?;
    if remembered_there {
        name_app(&id, Some(app_name))?;
    }
    if arrived || drawn {
        return draw_menu();
    }
    // In and out of a terminal with the switch as it was: only the popover
    // says where that is, and Lumi need not build its menu again.
    let _ = lumi::post(POPOVER, &popover_now(text_input::enabled()?, &lumi::settings()).to_string());
    Ok(())
}

/// Keep `value` under `key`, unless it is there already.
fn keep(key: &str, value: &str) -> Result<(), String> {
    let kept = lumi::storage::get(key)?;
    if kept.as_ref().is_some_and(|entry| entry.value == value) {
        return Ok(());
    }
    lumi::storage::put(key, value, kept.map(|entry| entry.rev))
        .map(|_| ())
        .map_err(lumi::storage::PutError::into_message)
}

/// The `switchSound` setting: a sound as the person moves the switch.
const SWITCH_SOUND: &str = "switchSound";

/// What the Settings tab sends once "Play a sound when switching" is turned
/// on, so the person hears what they chose.
const PREVIEW_SOUND: &str = "switch-sound";

/// The switch's sound, played by Lumi (`lumi::sound`): a marimba's two notes
/// rising as typing becomes Vietnamese and falling as it becomes English —
/// `sounds/make.py` makes both, and keeps the other candidates' recipes.
/// Played under one name, so a switch pressed twice in quick succession is
/// heard as the second press, Gõ Nhanh's own rule. A sound that cannot play
/// costs the switch nothing.
fn switch_sound(on: bool) {
    let cue = lumi::sound::Options { name: Some(SWITCH_SOUND.to_string()), ..Default::default() };
    let _ = lumi::sound::play(if on { "sounds/switch-on.wav" } else { "sounds/switch-off.wav" }, &cue);
}

struct VietnameseTyping;

impl Guest for VietnameseTyping {
    fn run_command(name: String, _params: String) -> Result<String, String> {
        match name.as_str() {
            "toggle" => toggle().map(|()| String::new()),
            other => Err(format!("no command named {other}")),
        }
    }

    fn run_node(name: String, _params: String, _items: String) -> Result<String, String> {
        Err(format!("no node named {name}"))
    }

    fn run_ui(window: String, request: String) -> Result<String, String> {
        if let Some(ask) = welcome::asked(&window, &request) {
            return welcome::answer(ask);
        }
        if window == POPOVER {
            return popover_request(&request);
        }
        if let Some(id) = menu::pressed(&window, &request) {
            return pressed(&id).map(|()| String::new());
        }
        if window == SETTINGS_TAB && request == LANGUAGE_CHANGED {
            return draw_menu().map(|()| String::new());
        }
        if window == SETTINGS_TAB && request == APPEARANCE_CHANGED {
            return apply_appearance().map(|()| String::new());
        }
        if window == SETTINGS_TAB && request == TYPING_ASKED {
            return Ok(typing_said(text_input::enabled()?).to_string());
        }
        if window == SETTINGS_TAB && request == TOGGLE_ASKED {
            toggle()?;
            return Ok(typing_said(text_input::enabled()?).to_string());
        }
        if window == SETTINGS_TAB && request == ICON_CHANGED {
            return draw_item(text_input::enabled()?, &lumi::settings()).map(|()| String::new());
        }
        if window == SETTINGS_TAB && request == PREVIEW_SOUND {
            switch_sound(true);
            return Ok(String::new());
        }
        if let Some(url) = about_link(&request).filter(|_| ABOUT_WINDOWS.contains(&window.as_str())) {
            return lumi::open_url(url).map(|()| String::new());
        }
        Err("no window".to_string())
    }

    fn on_lifecycle(event: Lifecycle) -> Result<(), String> {
        match event {
            Lifecycle::Installed => {
                menu::set_shown(false)?;
                // A look that cannot be put on is no reason to skip the
                // Welcome; it is still said, after.
                let look = apply_appearance();
                welcome::on_install().and(look)
            }
            Lifecycle::Updated(from) => {
                if drew_no_item(&from) {
                    menu::set_shown(false)?;
                }
                let look = apply_appearance();
                draw_menu().and(look)
            }
            Lifecycle::Uninstalling => Ok(()),
        }
    }

    fn on_event(name: String, payload: String) -> Result<(), String> {
        if let Some(keys) = text_input::keys(&name, &payload) {
            // The sealed run: settings and the answer, nothing else.
            let settings = Settings::from_json(&lumi::settings());
            let before = text_input::before(&name, &payload).unwrap_or_default();
            return match respond(&before, &keys, settings) {
                Some(edit) => text_input::answer(&edit),
                None => Ok(()),
            };
        }
        if let Some(focus) = focus_area::changed(&name, &payload) {
            return moved(focus);
        }
        if text_input::enabled_changed(&name, &payload).is_some() {
            return draw_menu();
        }
        Ok(())
    }
}

lumi::register!(VietnameseTyping);

#[cfg(test)]
mod tests {
    use super::*;

    const TELEX: Settings =
        Settings { vni: false, modern_tone: true, esc_restore: true, english_restore: false, auto_capitalize: false };

    /// A US layout's `KeyboardEvent.code` for a character.
    fn code(character: char) -> &'static str {
        match character {
            ' ' => "Space",
            '.' => "Period",
            ',' => "Comma",
            _ => "KeyA",
        }
    }

    /// Types `script` through `respond` the way Lumi's host does
    /// (`text_input::Session` in Lumi) — the keys of the word replayed, what
    /// came before it told beside them, the answer held to its bounds — and
    /// answers the document. `⌫` is Backspace, `⎋` Escape and `⏎` Return.
    fn typed(script: &str, settings: Settings) -> String {
        /// Lumi's bound on the keys of a replay, what came before included.
        const MAX_KEYS: usize = 32;
        let mut doc = String::new();
        let mut keys: Vec<text_input::Key> = Vec::new();
        let mut shadow = String::new();
        // The words committed since the caret moved, and a Return, newest
        // last: what a Backspace reaches back into and what is told before.
        let mut committed: Vec<(Vec<text_input::Key>, String)> = Vec::new();
        for character in script.chars() {
            let key = match character {
                '⌫' => text_input::Key { text: String::new(), code: "Backspace".to_string() },
                '⎋' => text_input::Key { text: String::new(), code: "Escape".to_string() },
                '⏎' => {
                    // The application's line break: the word ends, what came
                    // before is forgotten, and the Return stands before what
                    // follows.
                    doc.push('\n');
                    keys.clear();
                    shadow.clear();
                    committed = vec![(vec![text_input::Key { text: String::new(), code: "Enter".to_string() }], String::new())];
                    continue;
                }
                c => text_input::Key { text: c.to_string(), code: code(c).to_string() },
            };
            let backspace = key.code == "Backspace";
            let mut reached = false;
            if backspace && shadow.is_empty() {
                if committed.last().is_some_and(|(k, s)| !s.is_empty() && k.len() + keys.len() < MAX_KEYS) {
                    let (k, s) = committed.pop().expect("just read");
                    keys.splice(0..0, k);
                    shadow = s;
                    reached = true;
                } else {
                    committed.clear();
                }
            }
            let told = backspace || key.code == "Escape";
            if told && shadow.is_empty() && keys.is_empty() {
                // No word open: the application's own key.
                if backspace {
                    doc.pop();
                }
                committed.clear();
                continue;
            }
            keys.push(key.clone());
            let mut room = MAX_KEYS - keys.len();
            let mut told_words = 0;
            for (k, _) in committed.iter().rev() {
                if k.len() > room {
                    break;
                }
                room -= k.len();
                told_words += 1;
            }
            let before: Vec<text_input::Key> =
                committed[committed.len() - told_words..].iter().flat_map(|(k, _)| k.iter().cloned()).collect();
            let identity = match key.code.as_str() {
                "Backspace" => edit(1, "", false),
                "Escape" => edit(0, "", true),
                _ => edit(0, &key.text, false),
            };
            let answer = respond(&before, &keys, settings);
            if reached && answer.as_ref().is_some_and(|answer| answer.delete_before == 0) {
                // A reach back not taken: the application's Backspace.
                doc.pop();
                keys.clear();
                shadow.clear();
                committed.clear();
                continue;
            }
            let answer = answer.unwrap_or(identity);
            assert!(answer.delete_before as usize <= shadow.chars().count(), "{script:?}: deletes past the word");
            assert!(!answer.insert.chars().any(char::is_control), "{script:?}: a control character");
            for _ in 0..answer.delete_before {
                doc.pop();
                shadow.pop();
            }
            doc.push_str(&answer.insert);
            shadow.push_str(&answer.insert);
            if key.code == "Escape" {
                keys.clear();
                shadow.clear();
                committed.clear();
            } else if answer.commit {
                committed.push((std::mem::take(&mut keys), std::mem::take(&mut shadow)));
            }
        }
        doc
    }

    #[test]
    fn telex_types_vietnamese() {
        assert_eq!(typed("Tieengs Vieetj ", TELEX), "Tiếng Việt ");
        assert_eq!(typed("dduwowcj nguwowif ", TELEX), "được người ");
        assert_eq!(typed("hoaf ", TELEX), "hoà ", "modern tone placement by default");
        assert_eq!(typed("hoaf ", Settings { modern_tone: false, ..TELEX }), "hòa ");
    }

    #[test]
    fn vni_types_vietnamese() {
        let vni = Settings { vni: true, ..TELEX };
        assert_eq!(typed("Tie61ng Vie65t ", vni), "Tiếng Việt ");
    }

    #[test]
    fn backspace_and_escape_work_inside_a_word() {
        assert_eq!(typed("dduwowc⌫cj ", TELEX), "được ");
        assert_eq!(typed("vieet⎋", TELEX), "vieet", "Escape gives back the keys as typed");
        assert_eq!(typed("vieet⎋", Settings { esc_restore: false, ..TELEX }), "viêt");
    }

    #[test]
    fn english_words_can_be_kept_as_typed() {
        let keep = Settings { english_restore: true, ..TELEX };
        assert_eq!(typed("permission system ", keep), "permission system ");
    }

    #[test]
    fn sentences_begin_with_a_capital_when_asked() {
        let cap = Settings { auto_capitalize: true, ..TELEX };
        assert_eq!(typed("ok. ban ", TELEX), "ok. ban ", "off by default, as in Gõ Nhanh");
        assert_eq!(typed("ok. ban ", cap), "ok. Ban ");
        assert_eq!(typed("xin chaof. tooi ", cap), "xin chào. Tôi ");
        assert_eq!(typed("ok! ban ok? ban ", cap), "ok! Ban ok? Ban ");
        assert_eq!(typed("ok.  ban ", cap), "ok.  Ban ", "however many Spaces");
        assert_eq!(typed("ok. \"ban", cap), "ok. \"Ban", "past an opening quote");
        assert_eq!(typed("ok⏎ban ", cap), "ok\nBan ", "after a Return");
        assert_eq!(typed("ok. b⌫ban ", cap), "ok. Ban ", "the capital taken back comes again");
        assert_eq!(typed("ok.ban ", cap), "ok.ban ", "a dot with no Space ends no sentence");
        assert_eq!(typed("ok, ban ", cap), "ok, ban ");
        assert_eq!(typed("ok. ba1n ", Settings { vni: true, ..cap }), "ok. Bán ");
    }

    /// The engine opens a committed word again when Lumi tells it the word,
    /// the key that ended it and the Backspace — a guard on any engine bump.
    #[test]
    fn a_backspace_reaches_back_into_the_word_before() {
        assert_eq!(typed("hoa ⌫s", TELEX), "hoá");
        assert_eq!(typed("chuw ⌫x", TELEX), "chữ");
        assert_eq!(typed("hoa, ⌫⌫s", TELEX), "hoá");
        assert_eq!(typed("xin chao ⌫⌫⌫⌫⌫⌫s", TELEX), "xín");
        assert_eq!(typed("hoa ⌫1", Settings { vni: true, ..TELEX }), "hoá");
        assert_eq!(typed("ok⏎⌫x", TELEX), "okx", "a Return is never reached back into");
    }

    #[test]
    fn a_character_no_latin_key_types_ends_the_word_as_typed() {
        assert_eq!(physical(&text_input::Key { text: "å".to_string(), code: "KeyA".to_string() }), None);
        assert_eq!(typed("aå", TELEX), "aå");
    }

    #[test]
    fn the_engine_follows_the_layout_not_the_key_position() {
        // A Dvorak `s` sits where QWERTY has `;`: the character decides.
        let key = text_input::Key { text: "s".to_string(), code: "Semicolon".to_string() };
        assert_eq!(physical(&key), Some((kc::S, false, false)));
        let key = text_input::Key { text: "@".to_string(), code: "Digit2".to_string() };
        assert_eq!(physical(&key), Some((kc::N2, true, true)));
    }

    #[test]
    fn settings_arrive_as_strings() {
        let settings = serde_json::json!({
            "method": "vni", "modernTone": "false", "escRestore": "true", "englishRestore": "true", "autoCapitalize": "true",
        });
        assert_eq!(
            Settings::from_json(&settings),
            Settings { vni: true, modern_tone: false, esc_restore: true, english_restore: true, auto_capitalize: true }
        );
        assert_eq!(Settings::from_json(&serde_json::json!({})), TELEX);
    }

    #[test]
    fn the_rows_leave_lumis_menu_only_coming_from_a_version_without_an_item() {
        assert!(drew_no_item("0.1.0"));
        assert!(drew_no_item("0.0.9"));
        // Its own item was there already: the person's choice stands.
        assert!(!drew_no_item("0.1.1"));
        assert!(!drew_no_item("0.2.0"));
        assert!(!drew_no_item("1.0.0"));
        // Not three numbers: left alone.
        assert!(!drew_no_item("0.1.0-beta"));
        assert!(!drew_no_item("0.1"));
        assert!(!drew_no_item("0.1.0.1"));
        assert!(!drew_no_item(""));
    }

    /// Each row's id and tick, in order, separators as `-`.
    fn drawn(entries: &[menu::Entry]) -> Vec<(String, bool)> {
        entries
            .iter()
            .map(|entry| match entry.kind {
                menu::Kind::Separator => ("-".to_string(), false),
                _ => (entry.id.clone(), entry.checked),
            })
            .collect()
    }

    #[test]
    fn the_menu_holds_the_method_and_the_switches_the_settings_tab_holds() {
        let rows = |pairs: &[(&str, bool)]| pairs.iter().map(|(id, on)| (id.to_string(), *on)).collect::<Vec<_>>();
        // Never saved: every manifest default, Telex.
        assert_eq!(
            drawn(&menu_entries(true, &serde_json::json!({}))),
            rows(&[
                ("toggle", true),
                ("-", false),
                ("method:telex", true),
                ("method:vni", false),
                ("-", false),
                ("option:modernTone", true),
                ("option:escRestore", true),
                ("option:englishRestore", false),
                ("option:autoCapitalize", false),
                ("option:perApp", true),
                ("-", false),
                ("settings", false),
                ("-", false),
                ("quit", false),
            ])
        );
        let saved = serde_json::json!({
            "method": "vni", "modernTone": "false", "escRestore": "false",
            "englishRestore": "true", "autoCapitalize": "true", "perApp": "false",
        });
        let ticks: Vec<(String, bool)> =
            drawn(&menu_entries(false, &saved)).into_iter().filter(|(id, _)| id != "-").collect();
        assert_eq!(
            ticks,
            rows(&[
                ("toggle", false),
                ("method:telex", false),
                ("method:vni", true),
                ("option:modernTone", false),
                ("option:escRestore", false),
                ("option:englishRestore", true),
                ("option:autoCapitalize", true),
                ("option:perApp", false),
                ("settings", false),
                ("quit", false),
            ])
        );
    }

    #[test]
    fn the_menu_reads_in_the_display_language() {
        let labels = |language: serde_json::Value| -> Vec<String> {
            menu_entries(true, &serde_json::json!({ "language": language }))
                .into_iter()
                .filter(|entry| entry.kind != menu::Kind::Separator)
                .map(|entry| entry.label)
                .collect()
        };
        assert_eq!(
            labels(serde_json::json!("en")),
            [
                "Vietnamese typing",
                "Telex",
                "VNI",
                "Place tone marks the modern way",
                "Escape gives back the keys",
                "Keep English words as typed",
                "Capitalize sentences",
                "Remember on or off for each app",
                "Settings…",
                "Quit",
            ]
        );
        let vietnamese = [
            "Gõ tiếng Việt",
            "Telex",
            "VNI",
            "Đặt dấu kiểu mới",
            "Esc trả lại phím đã gõ",
            "Giữ nguyên từ tiếng Anh",
            "Tự viết hoa đầu câu",
            "Nhớ bật hay tắt cho từng ứng dụng",
            "Cài đặt…",
            "Thoát",
        ];
        assert_eq!(labels(serde_json::json!("vi")), vietnamese);
        // Never chosen, or a value this build does not know: Vietnamese.
        assert_eq!(labels(serde_json::Value::Null), vietnamese);
        assert_eq!(labels(serde_json::json!("fr")), vietnamese);
    }

    #[test]
    fn the_popover_shows_what_is_saved_and_the_app_only_when_remembered_per_app() {
        let notes = [("com.apple.Notes".to_string(), "Notes".to_string())];
        let state = popover_state(true, &serde_json::json!({}), Some("Slack"), &notes);
        assert_eq!(
            state,
            serde_json::json!({
                "v": 1,
                "on": true,
                "method": "telex",
                "options": {
                    "modernTone": true, "escRestore": true, "englishRestore": false, "autoCapitalize": false, "perApp": true,
                },
                "app": "Slack",
                "alike": [{ "id": "com.apple.Notes", "name": "Notes" }],
                "language": "vi",
            })
        );
        let shared = popover_state(false, &serde_json::json!({ "perApp": "false", "language": "en", "method": "vni" }), Some("Slack"), &notes);
        assert_eq!(shared["app"], serde_json::Value::Null, "the same in every app names none");
        assert_eq!(shared["alike"], serde_json::json!([]), "and shows no other app");
        assert_eq!(shared["on"], false);
        assert_eq!(shared["method"], "vni");
        assert_eq!(shared["language"], "en");
        assert_eq!(popover_state(true, &serde_json::json!({}), None, &[])["app"], serde_json::Value::Null);
    }

    /// Each move as the spec's table has it: the terminal goes as its app
    /// until it is switched in, then apart, and the app never follows it.
    #[test]
    fn a_terminal_is_remembered_apart_from_the_app_it_is_in() {
        let (mut apps, mut areas) = (serde_json::Map::new(), serde_json::Map::new());
        let (code, grip, terminal) = ("com.microsoft.VSCode", "com.jetbrains.datagrip", Some("terminal"));
        assert_eq!(remembered_at(&apps, &areas, code, terminal), None, "nothing kept: the switch is left alone");
        // Vietnamese was on, switched off in the terminal first.
        remember_at(&mut apps, &mut areas, code, terminal, false);
        assert_eq!(remembered_at(&apps, &areas, code, terminal), Some(false));
        assert_eq!(remembered_at(&apps, &areas, code, None), Some(true), "the editor goes back to what it was");
        // Switched in the editor, the terminal keeps its own.
        remember_at(&mut apps, &mut areas, code, None, false);
        remember_at(&mut apps, &mut areas, code, terminal, true);
        assert_eq!(remembered_at(&apps, &areas, code, None), Some(false), "a kept app is not written over");
        assert_eq!(remembered_at(&apps, &areas, code, terminal), Some(true));
        // Another IDE is another memory.
        assert_eq!(remembered_at(&apps, &areas, grip, terminal), None);
        remember_at(&mut apps, &mut areas, grip, None, false);
        assert_eq!(remembered_at(&apps, &areas, grip, terminal), Some(false), "its terminal goes as it does");
        assert_eq!(remembered_at(&apps, &areas, code, Some("elsewhere")), Some(false), "a place not kept is the app");
    }

    /// Switched off in a terminal, Vietnamese is back in an app nothing is
    /// remembered for; between two such apps the switch is left alone.
    #[test]
    fn what_was_switched_in_a_terminal_stays_in_it() {
        assert_eq!(on_arrival(None, true, Some(true)), Some(true), "out of the terminal, to an app never switched in");
        assert_eq!(on_arrival(Some(false), true, Some(true)), Some(false), "an app's own memory comes first");
        assert_eq!(on_arrival(None, false, Some(true)), None, "not out of a place: as it always was");
        assert_eq!(on_arrival(None, true, None), None, "nothing known from before");
    }

    /// What a version before places kept is read as it was, and a value
    /// nobody wrote there is no memory rather than a failure.
    #[test]
    fn what_was_kept_before_places_still_stands() {
        let apps = serde_json::json!({ "com.microsoft.VSCode": false }).as_object().cloned().expect("a map");
        let none = serde_json::Map::new();
        assert_eq!(remembered_at(&apps, &none, "com.microsoft.VSCode", Some("terminal")), Some(false));
        let mut broken = serde_json::json!({ "com.microsoft.VSCode": "?" }).as_object().cloned().expect("a map");
        assert_eq!(remembered_at(&apps, &broken, "com.microsoft.VSCode", Some("terminal")), Some(false));
        remember_at(&mut apps.clone(), &mut broken, "com.microsoft.VSCode", Some("terminal"), true);
        assert_eq!(remembered_at(&apps, &broken, "com.microsoft.VSCode", Some("terminal")), Some(true));
    }

    /// The per-app tile shows the other apps left as the switch is now, by
    /// name, and an app nobody named yet by its id.
    #[test]
    fn the_apps_alike_are_the_others_left_the_same_way() {
        let apps = serde_json::json!({
            "com.tinyspeck.slackmacgap": true,
            "com.apple.Notes": true,
            "com.apple.Terminal": false,
            "com.microsoft.VSCode": false,
            "org.example.unnamed": true,
            "com.apple.mail": "yes",
        });
        let names = serde_json::json!({
            "com.tinyspeck.slackmacgap": "Slack",
            "com.apple.Notes": "Notes",
            "com.apple.Terminal": "Terminal",
            "com.microsoft.VSCode": "Visual Studio Code",
            "com.apple.mail": "Mail",
        });
        let (apps, names) = (apps.as_object().unwrap(), names.as_object().unwrap());
        let ids = |list: Vec<(String, String)>| list.into_iter().map(|(id, name)| format!("{id}={name}")).collect::<Vec<_>>();
        assert_eq!(
            ids(alike(true, apps, names, Some("com.tinyspeck.slackmacgap"))),
            ["com.apple.Notes=Notes", "org.example.unnamed=org.example.unnamed"],
            "the app in front is the switch's own line, and a value that is not a switch is nobody's",
        );
        assert_eq!(
            ids(alike(false, apps, names, None)),
            ["com.apple.Terminal=Terminal", "com.microsoft.VSCode=Visual Studio Code"],
        );
        assert!(alike(true, &serde_json::Map::new(), names, None).is_empty());
    }

    /// The popover's look is its own setting, never one of the switches the
    /// menu and the popover draw.
    #[test]
    fn the_popover_appearance_is_a_setting_of_the_settings_tab_alone() {
        let look = |value: serde_json::Value| popover_appearance(&serde_json::json!({ "popoverAppearance": value }));
        assert_eq!(look("light".into()), "light");
        assert_eq!(look("dark".into()), "dark");
        assert_eq!(look("system".into()), "system");
        assert_eq!(look("sepia".into()), "system");
        assert_eq!(popover_appearance(&serde_json::json!({})), "system");
        let settings = serde_json::json!({ "popoverAppearance": "dark" });
        assert!(menu_entries(true, &settings).iter().all(|entry| !entry.id.contains("ppearance")));
        assert!(popover_state(true, &settings, None, &[])["options"].get("popoverAppearance").is_none());
        let manifest = include_str!("../manifest.toml");
        assert!(manifest.contains("name = \"popoverAppearance\"") && manifest.contains("default = \"system\""));
    }

    /// The popover and the right-click menu are two drawings of one state.
    #[test]
    fn the_popover_and_the_menu_never_disagree() {
        for settings in [
            serde_json::json!({}),
            serde_json::json!({ "method": "vni", "modernTone": "false", "englishRestore": "true", "perApp": "false" }),
        ] {
            for on in [true, false] {
                let state = popover_state(on, &settings, None, &[]);
                for entry in menu_entries(on, &settings) {
                    if let Some(setting) = entry.id.strip_prefix(OPTION_ROW) {
                        assert_eq!(state["options"][setting], entry.checked, "{setting}");
                    } else if let Some(method) = entry.id.strip_prefix(METHOD_ROW) {
                        assert_eq!(state["method"] == method, entry.checked, "{method}");
                    } else if entry.id == TOGGLE_ROW {
                        assert_eq!(state["on"], entry.checked);
                    }
                }
            }
        }
    }

    #[test]
    fn a_press_saves_the_other_of_what_its_tick_showed() {
        let none = serde_json::json!({});
        assert_eq!(press_of("method:vni", &none), Some(Press::Method("vni")));
        assert_eq!(press_of("method:telex", &none), Some(Press::Method("telex")));
        // Defaults count as what the tick showed.
        assert_eq!(press_of("option:modernTone", &none), Some(Press::Option { setting: "modernTone", on: false }));
        assert_eq!(
            press_of("option:englishRestore", &none),
            Some(Press::Option { setting: "englishRestore", on: true })
        );
        let saved = serde_json::json!({ "perApp": "false" });
        assert_eq!(press_of("option:perApp", &saved), Some(Press::Option { setting: "perApp", on: true }));
        assert_eq!(press_of("toggle", &none), Some(Press::Toggle));
        assert_eq!(press_of("settings", &none), Some(Press::Settings));
        assert_eq!(press_of("quit", &none), Some(Press::Quit));
        // Nothing this build draws: no method or setting it does not know.
        assert_eq!(press_of("method:viqr", &none), None);
        assert_eq!(press_of("option:language", &none), None);
        assert_eq!(press_of("about", &none), None);
    }

    /// Every row the menu draws is one a press is understood on.
    #[test]
    fn every_row_drawn_is_one_a_press_reaches() {
        let settings = serde_json::json!({});
        for entry in menu_entries(true, &settings) {
            if entry.kind != menu::Kind::Separator {
                assert!(press_of(&entry.id, &settings).is_some(), "{}", entry.id);
            }
        }
    }

    #[test]
    fn the_menu_row_reads_in_the_display_language() {
        assert_eq!(menu_label(Some("en")), "Vietnamese typing");
        assert_eq!(menu_label(Some("vi")), "Gõ tiếng Việt");
        // Never chosen, or a value this build does not know: Vietnamese, the
        // manifest's default.
        assert_eq!(menu_label(None), "Gõ tiếng Việt");
        assert_eq!(menu_label(Some("fr")), "Gõ tiếng Việt");
    }

    /// The item says the switch at a glance: V on, E off, each a file the
    /// package ships, and its tooltip in the display language.
    #[test]
    fn the_menu_bar_item_shows_the_switch() {
        let letter = serde_json::json!({});
        assert_eq!(menu_bar_icon(true, &letter), "menu-bar-v-letter.svg");
        assert_eq!(menu_bar_icon(false, &letter), "menu-bar-e-letter.svg");
        let boxed = serde_json::json!({ "menuBarIcon": "boxed" });
        assert_eq!(menu_bar_icon(true, &boxed), "menu-bar-v.svg");
        assert_eq!(menu_bar_icon(false, &boxed), "menu-bar-e.svg");
        let outlined = serde_json::json!({ "menuBarIcon": "outlined" });
        assert_eq!(menu_bar_icon(true, &outlined), "menu-bar-v-outlined.svg");
        assert_eq!(menu_bar_icon(false, &outlined), "menu-bar-e-outlined.svg");
        // A look this build does not know is the default's.
        assert_eq!(menu_bar_icon(true, &serde_json::json!({ "menuBarIcon": "round" })), "menu-bar-v-letter.svg");
        for look in [letter, outlined, boxed] {
            for on in [true, false] {
                let file = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("ui").join(menu_bar_icon(on, &look));
                assert!(file.is_file(), "{} ships", file.display());
            }
        }
        assert_eq!(typing_said(false), serde_json::json!({ "v": 1, "typing": false }));
        assert_eq!(menu_bar_tooltip(true, Some("en")), "Vietnamese typing is on");
        assert_eq!(menu_bar_tooltip(false, None), "Gõ tiếng Việt: đang tắt");
    }

    #[test]
    fn the_acknowledgements_open_only_their_own_links() {
        assert_eq!(about_link("engine"), Some("https://github.com/khaphanspace/gonhanh.org"));
        // The store page is Lumi's About's to link to now.
        assert_eq!(about_link("homepage"), None);
        assert!(about_link("hunspell").is_some() && about_link("aspell").is_some());
        // Anything else a page sends opens nothing, a URL included.
        assert_eq!(about_link("https://example.com"), None);
        assert_eq!(about_link(""), None);
    }

    /// Every link the page and its sheet send is one the component opens —
    /// or the Welcome, which it opens again — and every sheet the page opens
    /// is one the manifest declares: a word the component does not know
    /// would be a dead press.
    #[test]
    fn the_about_pages_ask_only_for_what_exists() {
        let quoted = |page: &'static str, attribute: &str| -> Vec<&'static str> {
            let marker = format!("{attribute}=\"");
            page.match_indices(&marker)
                .map(|(at, _)| {
                    let rest = &page[at + marker.len()..];
                    &rest[..rest.find('"').expect("a closing quote")]
                })
                .collect()
        };
        let page = include_str!("../ui/settings.html");
        let sheet = include_str!("../ui/document.html");
        let opened: Vec<&str> = quoted(page, "data-open").into_iter().chain(quoted(sheet, "data-open")).collect();
        assert!(opened.len() >= 4, "{opened:?}");
        assert!(opened.contains(&"welcome"), "the page no longer opens the Welcome again");
        for word in quoted(sheet, "data-open") {
            assert!(about_link(word).is_some(), "the sheet opens {word:?}, which ABOUT_LINKS does not answer");
        }
        for word in quoted(page, "data-open") {
            let known = welcome::asked(SETTINGS_TAB, word) == Some(welcome::Ask::Open);
            assert!(known, "a page opens {word:?}, which neither ABOUT_LINKS nor the Welcome answers");
        }
        let manifest = include_str!("../manifest.toml");
        let sheets = quoted(page, "data-sheet");
        assert_eq!(sheets, ["licence", "notices"]);
        for name in sheets {
            assert!(manifest.contains(&format!("[[sheet]]\nname = \"{name}\"")), "the page opens the undeclared sheet {name:?}");
        }
        // The engine's licence is read from the notices file the sheet ships.
        let notices = include_str!("../ui/THIRD-PARTY-NOTICES.txt");
        assert!(notices.contains("BSD 3-Clause License") && notices.contains("SUCH DAMAGE."));
    }
}
