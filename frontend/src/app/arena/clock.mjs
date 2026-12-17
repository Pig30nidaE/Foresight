// Event clocks are authoritative; only an unanswered provider request runs locally.
export function clockSnapshot(events, selectedPly, now) {
  const timed = events.filter((event) => event.data.clock_ms &&
    typeof event.data.clock_ms.white === "number" && typeof event.data.clock_ms.black === "number");
  if (!timed.length) return null;
  if (selectedPly !== undefined) {
    const settled = selectedPly == null ? null : [...timed].reverse().find((event) => event.type === "attempt" && event.ply <= selectedPly);
    const initial = timed.find((event) => event.type === "turn");
    const snapshot = settled ?? initial;
    return snapshot ? { ...snapshot.data.clock_ms, active: null } : null;
  }
  const latest = timed[timed.length - 1];
  const clock = { ...latest.data.clock_ms, active: null };
  // While the server waits to ask again after a failed request, the clock stands still.
  const asking = latest.type === "turn" || (latest.type === "retry" && latest.data.state === "asking");
  if (asking && !events.some((event) => event.seq > latest.seq && (event.type === "attempt" || event.type === "move" || event.type === "finished"))) {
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
