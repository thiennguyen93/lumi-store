// What has been used, the newest first: what the panel opens on, so that
// Return sends the last one again.

/** `used` with the newest first. Kept by an older version, it was in the
 *  order of how much each is used. */
export const newestFirst = (used) => [...used].sort((a, b) => b.at - a.at);

/** `used` once `emoji` is used at `now`, in seconds: as src/mine.rs will have
 *  it. The panel is put away before that is saved, and is drawn then for its
 *  next opening. */
export function useOne(used, emoji, now) {
  const before = used.find((one) => one.emoji === emoji);
  const at = Math.max(now, used[0]?.at ?? 0);
  return [{ emoji, weight: (before?.weight ?? 0) + 1, at }, ...used.filter((one) => one !== before)];
}
