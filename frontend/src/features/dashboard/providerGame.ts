/** Only link to a game on its provider, never to an arbitrary URL from an export. */
export function providerGameHref(value: string | null | undefined, analysis = false): string | null {
  if (!value) return null;
  const chess = /^https?:\/\/(?:www\.)?chess\.com\/game\/(live|daily)\/(\d+)\/?(?:[?#].*)?$/i.exec(value);
  if (chess) return `https://www.chess.com/analysis/game/${chess[1].toLowerCase()}/${chess[2]}/analysis`;
  const lichess = /^https?:\/\/(?:www\.)?lichess\.org\/([a-z0-9]+(?:\/(?:black|white))?)\/?(?:[?#].*)?$/i.exec(value);
  if (lichess) return `https://lichess.org/${lichess[1]}${analysis ? "#analysis" : ""}`;
  return null;
}
