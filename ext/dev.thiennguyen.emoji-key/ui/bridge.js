// Asking Lumi: the component's answers, the settings, the panel's own window.

import { DEFAULTS } from "./look.js";
import { newestFirst } from "./used.js";

async function ask(path, method, body) {
  const answer = await fetch(`/__lumi__/${path}`, body === undefined ? { method } : { method, body: JSON.stringify(body) });
  const text = await answer.text();
  if (!answer.ok) throw new Error(text || `Lumi answered ${answer.status}`);
  return text;
}

/** One request of the component's `run_ui`, by kind. */
export async function call(kind, more = {}) {
  const text = await ask("call", "POST", { kind, ...more });
  return text ? JSON.parse(text) : null;
}

/** Lumi's answer over the defaults, every value as text; a name the manifest
 *  does not declare is passed over. */
export const settled = (values) =>
  Object.fromEntries(Object.entries(DEFAULTS).map(([name, fallback]) => [name, Object.hasOwn(values ?? {}, name) ? String(values[name]) : fallback]));

export const readSettings = async () => settled(JSON.parse(await ask("settings", "GET")));
export const saveSettings = (changed) => ask("settings", "PUT", changed);
export const resize = (size) => ask("size", "POST", size);
/** A name beside an element of the panel, drawn by Lumi. */
export const showTip = (tip) => ask("tip", "POST", tip);
export const hideTip = () => ask("tip", "DELETE");
export const dragWindow = () => ask("drag", "POST");

/** What is pinned and used, in the shape src/mine.rs keeps. */
export const mineOf = (value) => ({ pins: value?.pins ?? [], used: newestFirst(value?.used ?? []) });
