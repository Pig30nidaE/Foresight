import type { I18nKey } from "@/shared/lib/i18n";

export function parsePgnHeader(pgn: string, key: string): string | null {
  return new RegExp(`^\\[${key}\\s+"([^"]*)"\\]`, "m").exec(pgn)?.[1] ?? null;
}

export function getTimeControl(pgn: string): string | null {
  const control = parsePgnHeader(pgn, "TimeControl");
  if (!control || control === "-" || control === "?") return null;
  const match = /^(\d+)(?:\+(\d+))?$/.exec(control);
  if (!match) return control;
  const base = Number(match[1]);
  const duration = base % 30 === 0 ? base / 60 : `${base}s`;
  return `${duration}+${match[2] ?? 0}`;
}

const terminations: [RegExp, I18nKey][] = [
  [/checkmate/i, "term.checkmate"], [/resign/i, "term.resignation"], [/time/i, "term.timeout"],
  [/stalemate/i, "term.stalemate"], [/repetition/i, "term.repetition"], [/insufficient/i, "term.insufficient"],
  [/50|fifty/i, "term.fifty"], [/agreed|draw/i, "term.agreed"], [/abandon/i, "term.abandoned"],
];

export function getTerminationKey(pgn: string) {
  const term = parsePgnHeader(pgn, "Termination");
  return term ? terminations.find(([pattern]) => pattern.test(term))?.[1] : undefined;
}
