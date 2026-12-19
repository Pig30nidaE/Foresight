import { fromPgn, moveLabel, TRAP } from "../analysis/game";

export type BookEntry = { name: string; pgn: string; eco?: string };
type Line = BookEntry & { fen: string; move: string; square: string; href: string };
export type OpeningCardData = { root: Line; rows: Line[]; previews: Line[] };

export function analysisHref({ name, pgn }: BookEntry, ply?: number) {
  const query = new URLSearchParams({ pgn: pgn.startsWith("[") ? pgn : `[Opening "${name.replaceAll('"', '\\"')}"]\n\n${pgn}` });
  if (ply !== undefined) query.set("ply", String(ply));
  return `/lab/analysis?${query}`;
}

// The editorial index and diagrams use the same playable move data as the links.
function line(name: string, pgn: string, ply?: number): Line {
  const game = fromPgn(pgn, ply);
  const current = game.line[game.ply];
  return {
    name, pgn, fen: current.fen, move: moveLabel(current.move!), square: current.move!.to,
    href: analysisHref({ name, pgn }, game.ply),
  };
}

const king = line("King’s Pawn Game", "1. e4");
const open = line("Open Game", "1. e4 e5");
const kingKnight = line("King’s Knight Opening", "1. e4 e5 2. Nf3");
const sicilian = line("Sicilian Defense", "1. e4 c5");
const french = line("French Defense", "1. e4 e6");
const caro = line("Caro-Kann Defense", "1. e4 c6");
const philidor = line("Philidor Defense", "1. e4 e5 2. Nf3 d6");
const italian = line("Italian Game", "1. e4 e5 2. Nf3 Nc6 3. Bc4");
const spanish = line("Ruy Lopez", "1. e4 e5 2. Nf3 Nc6 3. Bb5");
const piano = line("Giuoco Piano", `${italian.pgn} Bc5`);
const knights = line("Two Knights Defense", `${italian.pgn} Nf6`);
const hungarian = line("Hungarian Defense", `${italian.pgn} Be7`);
const paris = line("Paris Defense", `${italian.pgn} d6`);
const queen = line("Queen’s Pawn Game", "1. d4");
const closed = line("Closed Game", "1. d4 d5");
const gambit = line("Queen’s Gambit", "1. d4 d5 2. c4");
const trap = line("Philidor Defense", TRAP, 10);
const sacrifice = line("Nxe5", TRAP, 9);
const trapReply = line("6. Bxf7+ Ke7 7. Nd5#", TRAP, 11);
const trapAlternative = line("6. Qxg4", '[Opening "Philidor Defense · Légal’s Trap"]\n\n1. e4 e5 2. Nf3 d6 3. Bc4 Bg4 4. Nc3 g6 5. Nxe5 dxe5 (5... Bxd1 6. Bxf7+ Ke7 7. Nd5#) 6. Qxg4', 10);

export const featured = [italian, philidor, sicilian, spanish, gambit, caro, french, piano, knights, hungarian, paris];

export function openingCards(ko: boolean): OpeningCardData[] {
  const kings = [open, sicilian, french, caro];
  const replies = [piano, knights, hungarian, paris];
  return [
    { root: king, rows: kings, previews: kings },
    { root: italian, rows: replies, previews: replies },
    { root: open, rows: [philidor, italian, spanish], previews: [kingKnight] },
    {
      root: { ...trap, pgn: "Légal’s Trap · 5. Nxe5 Bxd1" },
      rows: [{ ...sacrifice, name: ko ? "Bxd1 또는 dxe5" : "Bxd1 or dxe5" }, { ...trap, name: trapReply.name }, trapAlternative],
      previews: [trapReply],
    },
    { root: queen, rows: [queen, closed, gambit], previews: [closed] },
  ];
}
