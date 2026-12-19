import type { KeyboardEvent } from "react";

export function moveFromKey(event: KeyboardEvent, current: number, last: number, first = 0) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  let next: number;
  switch (event.key) {
    case "ArrowLeft": next = Math.max(first, current - 1); break;
    case "ArrowRight": next = Math.min(last, current + 1); break;
    case "Home": next = first; break;
    case "End": next = last; break;
    default: return;
  }
  event.preventDefault();
  event.stopPropagation();
  return next;
}

// Each row contains buttons for plies 1..N. Only the replay also has a
// focusable starting position (the enclosing board group, not a move).
export function focusMoveFromKey(event: KeyboardEvent<HTMLElement>, first: 0 | 1) {
  const row = event.currentTarget;
  if (!(event.target instanceof HTMLButtonElement)) return;
  const next = moveFromKey(event, Number(event.target.value), row.childElementCount, first);
  if (next === undefined) return;
  const focus = next ? row.children[next - 1] : row.closest('[role="group"]');
  if (focus instanceof HTMLElement) focus.focus({ preventScroll: true });
  return next;
}
