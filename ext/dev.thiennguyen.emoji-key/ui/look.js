// What the panel wears, as the settings say: shared by the panel, which wears
// it, and the Settings tab, which only names it.

export const HUES = { blue: "#378add", purple: "#8e5bd9", pink: "#e0559a", orange: "#e8820c", green: "#2fa35a", gray: "#85858c" };

export const SIZES = { small: { width: 400, height: 370 }, medium: { width: 464, height: 440 }, large: { width: 560, height: 490 } };

/** The manifest's `[[settings]]` and their defaults, for a page drawn before
 *  Lumi has answered, and for Reset. */
export const DEFAULTS = {
  language: "en",
  appearance: "system",
  glass: "popover",
  solid: "70",
  highlight: "blue",
  size: "medium",
  columns: "10",
  opens: "last",
  groups: "top",
  titles: "true",
  details: "true",
  enlarge: "false",
  tone: "0",
  after: "close",
  "chat-words": "true",
  "show-used": "true",
  "used-rows": "2",
  kaomoji: "true",
  "mini-layout": "row",
  "mini-size": "medium",
  "mini-count": "6",
  "mini-name": "true",
  "mini-empty": "used",
};

/** The mini panel's measures, in pixels: as Lumi draws it (`theirStyle` in
 *  its src/suggest/Theirs.tsx). A row's cell and its emoji; a list's width and
 *  its emoji. */
export const MINI = { row: { small: [32, 18], medium: [38, 22], large: [48, 29] }, list: { small: [250, 13], medium: [270, 17], large: [300, 21] } };

/** How many it holds: a list is as long as it is tall, so no more than six. */
export const miniCount = (settings) => (settings["mini-layout"] === "list" ? Math.min(6, Number(settings["mini-count"])) : Number(settings["mini-count"]));

/** What Reset puts back: the look and the layout, not the language or the
 *  person's emoji. */
export const LOOKS = ["appearance", "glass", "solid", "highlight", "size", "columns", "opens", "groups", "titles", "details", "enlarge", "used-rows", "mini-layout", "mini-size", "mini-count", "mini-name"];
