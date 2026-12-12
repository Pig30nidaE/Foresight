import type { ArenaEvent, Match } from "@/features/arena/data/types";

export type LiveMatch = Match & {
  played: ArenaEvent[];
  buffer: ArenaEvent[];
  moving: ArenaEvent | null;
  motion: "intro" | "finish" | null;
};
export function receive(game: LiveMatch, events: ArenaEvent[], animate: boolean): LiveMatch;
export function reveal(game: LiveMatch, event: ArenaEvent): LiveMatch;
export function landed(game: LiveMatch, event: ArenaEvent): LiveMatch;
