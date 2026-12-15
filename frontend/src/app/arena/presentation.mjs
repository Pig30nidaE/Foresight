// The provider and game clock keep running. Only the spectator's event cursor waits.
export function receive(game, events, animate) {
  const batch = game.buffer.length ? game.buffer.concat(events) : events;
  if (!animate) {
    const moves = batch.filter(event => event.type === "move");
    return { ...game, events: batch.length ? game.events.concat(batch) : game.events,
      played: moves.length ? game.played.concat(moves) : game.played, buffer: [], moving: null, motion: null };
  }
  if (game.moving || game.buffer.length) return { ...game, buffer: batch };
  // Never publish the next turn, its clock, review, or a result before this move.
  const boundary = batch.findIndex(e => e.type === "opening_move" || e.type === "move" || e.type === "finished");
  const visible = boundary < 0 ? batch : batch.slice(0, boundary);
  return { ...game, events: visible.length ? game.events.concat(visible) : game.events,
    buffer: boundary < 0 ? [] : batch.slice(boundary),
    motion: !game.events.length && batch[0]?.type === "turn" ? "intro" : game.motion };
}

export function reveal(game, event) {
  if (game.moving || game.buffer[0] !== event) return game;
  const finish = event.type === "finished";
  return { ...game, events: game.events.concat(event), buffer: game.buffer.slice(1),
    played: event.type === "move" ? game.played.concat(event) : game.played, moving: finish ? null : event,
    motion: finish ? "finish" : game.motion };
}

export function landed(game, event) {
  if (game.moving !== event) return game;
  return receive({ ...game, moving: null, buffer: [] }, game.buffer, true);
}
