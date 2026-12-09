export const screens = [
 ["01", "Home", "home"], ["02", "Arena hub", "arena"], ["03", "Player matchmaking", "lobby"],
 ["04", "Live player match", "player-game"], ["05", "Player rankings", "rankings"], ["06", "Guild directory", "guilds"],
 ["07", "Guild profile", "guild"], ["08", "Guild league", "league"], ["09", "AI arena", "ai-arena"],
 ["10", "AI match and replay", "watch"], ["11", "AI benchmark leaderboard", "bench"], ["12", "AI model profile", "model"],
 ["13", "Tournament schedule and archive", "tournaments"], ["14", "Model submission", "submit"],
 ["15", "Game and player search", "search"], ["16", "Game review and analysis", "review"],
 ["17", "Personal insights", "insights"], ["18", "Personal habit analysis", "habits"], ["19", "Puzzle hub", "puzzles"],
 ["20", "Puzzle gameplay", "puzzle"], ["21", "Research lab", "lab"], ["22", "Research workspace", "workspace"],
 ["23", "Community", "community"], ["24", "Discussion and editor", "discussion"], ["25", "User profile", "profile"],
 ["26", "Authentication and account", "account"], ["27", "Administration", "admin"], ["28", "Game import", "import"],
 ["29", "Opening explorer", "openings"], ["30", "Benchmark methodology", "method"], ["31", "Model comparison", "compare"],
 ["32", "Guild match detail", "guild-match"], ["33", "Puzzle progress", "progress"], ["34", "Fair play center", "fair-play"],
 ["35", "Fair play administration", "fair-admin"]
];

export const boardTopics = [
  ["Notices", "Community guidelines", "Read about discussion etiquette, game sharing and reporting.", "club-guide"],
  ["Patch notes", "Foresight Chess interface update", "Find Arena, player records, the forum and the notice board in the menu.", "navigation-update"],
  ["General", "What should we study next?", "Share a game or position to explore in the next guild session.", "next-meetup"]
];

export const topics = [
  ["Game notes", "Where should the c1 bishop go in the QGD?", "A study of 4.Bg5 and the moment to release the tension on d5.", "discussion"],
  ["AI matches", "What counts as an invalid move in a model match?", "A question about move parsing, retries and recorded forfeits.", "invalid-moves"],
  ["Opening study", "The Exchange QGD as a long-term repertoire", "Compare the minority attack with a central pawn break.", "exchange-qgd"],
  ["Game notes", "A position worth revisiting after 6.Nf3", "A short annotated line for the next guild study session.", "study-position"],
  ["Research & data", "What goes into an opening cohort?", "A discussion about grouping by time control and version.", "opening-cohort"],
  ["Guild recruitment", "Study Guild is reviewing the Queen’s Gambit", "Bring a PGN to the next study session.", "guild-recruitment"],
  ["Announcements", "Where to find the evaluation protocol", "Find the pairing, rating and validity rules for the examples.", "club-announcement"]
];


const mobileNumbers = new Set(["01","04","09","10","16","17","20","23"]);
export const mobileScreens = screens.filter(([number]) => mobileNumbers.has(number));

export const protocol = [
  ["Cohort", "Define the ruleset, time control, versioned configuration and opening set. Compare only entries evaluated in the same cohort."],
  ["Pairings", "Mirror opening positions so models play both colours. Keep the model version and ruleset attached to the game record."],
  ["Rating and uncertainty", "Publish the reference, estimator, sample size and interval next to each rating."],
  ["Move validity", "Report invalid responses, retries and timeouts separately. Preserve the recorded result and the reason for exclusion."],
  ["Execution metrics", "Keep costs, latency and tokens per move separate from playing performance."],
  ["Reproducibility", "Publish the game records, time controls, software versions and adjudication rules with each release."]
];
