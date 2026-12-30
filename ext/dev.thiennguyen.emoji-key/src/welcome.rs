//! The Welcome window (`ui/welcome.html`): the tour `on_lifecycle` opens. What
//! Emoji Key does, a line to try it on, the panel and its shortcut, and where
//! it works.
//!
//! **On install, and once on an update from before 0.3.0**, where emoji as you
//! type came. An update after that opens nothing: a window over whatever the
//! person was doing is too much for news the changelog has.
//!
//! The page keeps the tour itself. It asks here only why it was opened, and
//! for the two ways out; the rest is asked as the other pages ask it.

use lumi::storage;
use lumi_extension_api as lumi;
use serde_json::{json, Value};

/// The window, as the manifest names it.
pub const WELCOME: &str = "welcome";

/// The storage key that says why the window is open: the version an update
/// replaced, or [`FRESH`]. The page is not told by Lumi, so it is written down
/// here and taken by the page's first request: opened again later, from Lumi's
/// About page, the tour is a plain welcome.
const WHY: &str = "welcome";

/// A first install, on which the page may pick the language.
const FRESH: &str = "new";

/// Whether an update from `from` opens the tour. A version that does not read
/// as one is no reason to.
fn is_news_to(from: &str) -> bool {
    let mut parts = from.trim().split('.').map(str::parse::<u64>);
    matches!((parts.next(), parts.next()), (Some(Ok(0)), Some(Ok(minor))) if minor < 3)
}

pub fn on_install() -> Result<(), String> {
    open(FRESH)
}

pub fn on_update(from: &str) -> Result<(), String> {
    if is_news_to(from) { open(from.trim()) } else { Ok(()) }
}

fn open(why: &str) -> Result<(), String> {
    let rev = storage::get(WHY)?.map(|entry| entry.rev);
    storage::put(WHY, why, rev).map_err(storage::PutError::into_message)?;
    lumi::open_window(WELCOME)
}

/// Why the window is open, said once.
pub fn why() -> Result<Value, String> {
    let why = storage::get(WHY)?.map(|entry| entry.value);
    if why.is_some() {
        storage::delete(WHY)?;
    }
    let fresh = why.as_deref() == Some(FRESH);
    Ok(json!({ "fresh": fresh, "from": why.filter(|_| !fresh) }))
}

/// Out of the tour, and into the Settings tab with `settings`.
pub fn leave(settings: bool) -> Result<Value, String> {
    lumi::close_window(WELCOME)?;
    if settings {
        lumi::open_settings()?;
    }
    Ok(Value::Null)
}

#[cfg(test)]
mod tests {
    use super::is_news_to;

    #[test]
    fn only_an_update_from_before_0_3_opens_the_tour() {
        for from in ["0.1.0", "0.2.0", "0.2.12", " 0.2.1 "] {
            assert!(is_news_to(from), "{from} should open it");
        }
        for from in ["0.3.0", "0.3.1", "0.10.0", "1.0.0", "1.2.0", "", "garbage", "0", "x.1.0"] {
            assert!(!is_news_to(from), "{from} should not open it");
        }
    }
}
