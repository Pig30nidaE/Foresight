function hasClock({ data: { clock_ms: clock } }) {
  return typeof clock?.white === "number" && typeof clock.black === "number";
}

// Event clocks are authoritative; only an unanswered provider request runs locally.
export function clockSnapshot(events, selectedPly, now) {
  if (selectedPly !== undefined) {
    const settled = selectedPly === null ? null : events.findLast(event =>
      event.type === "attempt" && event.ply <= selectedPly && hasClock(event));
    // With no provider turns, the final clock is also the initial clock.
    const snapshot = settled ?? events.find(event => event.type === "turn" && hasClock(event))
      ?? events.find(event => event.type === "finished" && hasClock(event));
    return snapshot ? { ...snapshot.data.clock_ms, active: null } : null;
  }

  // The snapshot and streamed events are in sequence order. Only the suffix
  // after the last clock can stop it, even if the last move carries no time.
  const index = events.findLastIndex(hasClock);
  if (index < 0) return null;
  const latest = events[index];
  const clock = { ...latest.data.clock_ms, active: null };
  if (latest.type === "turn") {
    for (let i = index + 1; i < events.length; i++) {
      const { type } = events[i];
      if (type === "attempt" || type === "move" || type === "finished") return clock;
    }
    const color = latest.data.color;
    const started = Date.parse(latest.at);
    if ((color === "white" || color === "black") && Number.isFinite(started)) {
      clock[color] = Math.max(0, clock[color] - Math.max(0, now - started));
      clock.active = color;
    }
  }
  return clock;
}

export function formatClock(ms) {
  const seconds = Math.ceil(Math.max(0, ms) / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
