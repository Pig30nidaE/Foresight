const routeEntries = [
  ["home", "/"], ["arena", "/arena"], ["lobby", "/arena/play"], ["player-game", "/arena/game"],
  ["rankings", "/arena/rankings"], ["guilds", "/guilds"], ["guild", "/guilds/study-club"],
  ["league", "/guilds/league"], ["guild-match", "/guilds/league/match"],
  ["ai-arena", "/arena/ai"], ["watch", "/arena/replay"], ["tournaments", "/arena/tournaments"],
  ["bench", "/benchmark"], ["model", "/benchmark/model"], ["submit", "/benchmark/submit"],
  ["method", "/benchmark/methodology"], ["compare", "/benchmark/compare"],
  ["records", "/dashboard"], ["search", "/library/search"], ["study", "/study"], ["review", "/study/review"],
  ["insights", "/study/insights"], ["habits", "/study/habits"], ["import", "/study/import"],
  ["openings", "/study/openings"], ["puzzles", "/study/puzzles"], ["puzzle", "/study/puzzles/play"],
  ["progress", "/study/puzzles/progress"], ["lab", "/research"], ["workspace", "/research/workspace"],
  ["community", "/forum"], ["discussion", "/community/discussion"],
  ["board", "/board"], ["board-post", "/community/board-post"], ["profile", "/account/profile"],
  ["account", "/account"], ["admin", "/admin"], ["fair-play", "/fair-play"],
  ["fair-admin", "/admin/fair-play"], ["report", "/fair-play/report"], ["index", "/screens"]
];
const byScreen = new Map(routeEntries.map(([screen, path]) => [screen, screen === "home" ? "/" : "/design" + path]));
const byPath = new Map(routeEntries.map(([screen, path]) => [path, screen]));
byPath.set("/community", "community");


export function screenForPath(path) {
  return byPath.get(path);
}

export function hrefFor(target) {
  const [screen, ...parameters] = target.split("&");
  const path = byScreen.get(screen);
  if (!path) throw new Error("Unknown Foresight view: " + screen);
  return parameters.length ? path + "?" + parameters.join("&") : path;
}
