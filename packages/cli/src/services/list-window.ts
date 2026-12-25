/**
 * First visible row of a scrolled list. Derive it on every render, because the
 * terminal can be resized without a key press to move the stored offset.
 */
export function getListWindowStart(offset: number, focusIndex: number, limit: number, total: number): number {
  const followingFocus = Math.min(Math.max(offset, focusIndex - limit + 1), focusIndex)
  return Math.max(0, Math.min(followingFocus, total - limit))
}
