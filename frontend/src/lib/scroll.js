// P3 (#114): a scroll container is "pinned to bottom" when the reader is parked
// at (or within 40px of) the end — the only state in which auto-following a
// stream is welcome. Anywhere higher, the reader is reading; leave it alone.
const PIN_THRESHOLD_PX = 40;

export function isPinnedToBottom(el) {
  if (!el) return false;
  return el.scrollHeight - el.scrollTop - el.clientHeight <= PIN_THRESHOLD_PX;
}
