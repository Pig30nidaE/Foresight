import { Chess } from "chess.js";

const pad = value => String(value).padStart(2, "0");

/** PGN of everything played so far, including the drawn opening. */
export function matchPgn(match) {
  const chess = new Chess(match.start_fen);
  const started = match.events[0]?.at ? new Date(match.events[0].at) : null;
  const finished = match.events.findLast(event => event.type === "finished");
  const moves = [...match.moves, ...match.events.filter(event => event.type === "move").map(event => event.data.uci)];
  const headers = {
    Event: "Foresight Arena", Site: "Foresight",
    Date: started ? `${started.getFullYear()}.${pad(started.getMonth() + 1)}.${pad(started.getDate())}` : "????.??.??",
    Round: "-", White: match.white, Black: match.black,
    // PGN knows no other results; an interrupted match stays undecided.
    Result: ["1-0", "0-1", "1/2-1/2"].includes(finished?.data.result) ? finished.data.result : "*",
  };
  if (finished?.data.reason) headers.Termination = String(finished.data.reason);
  const clock = match.settings?.time_control;
  if (clock) headers.TimeControl = `${clock.initial_ms / 1000}+${clock.increment_ms / 1000}`;
  for (const [key, value] of Object.entries(headers)) chess.setHeader(key, value);
  for (const uci of moves) chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
  return `${chess.pgn({ maxWidth: 80 }).trimEnd()}\n`;
}

export const chessComUrl = fen => `https://www.chess.com/analysis?fen=${encodeURIComponent(fen)}`;
export const lichessUrl = fen => `https://lichess.org/analysis/${fen.replaceAll(" ", "_")}`;
