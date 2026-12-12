const details = {
  "lobby": ["Arena / Play", "Find a game", "Choose a time control, then find an opponent or open a private challenge.", "form", [
    ["Time control", "Blitz 3+2|Rapid 10+5|Classical 30+0"], ["Visibility", "Public matchmaking|Private challenge"], ["Rating", "Rated|Casual"]
  ], [["Player board", "player-game"], ["Player rankings", "rankings"]], "Find opponent"],
  "rankings": ["Arena / Players", "Player rankings", "Browse the standings by time control and season.", "table", [
    ["Rank", "Player", "Division", "Record"], ["1", "Example player A", "Rapid", "12 games"], ["2", "Example player B", "Rapid", "12 games"], ["3", "Example player C", "Rapid", "11 games"]
  ], [["Find a game", "lobby"], ["Guild directory", "guilds"]]],
  "guilds": ["Arena / Guilds", "Guild directory", "Find a guild by activity, time zone or competition division.", "list", [
    ["Example study club", "Weekly annotated-game review. Open to new members.", "guild"], ["Guild league", "View pairings, standings and team fixtures.", "league"]
  ], [["Guild profile", "guild"], ["League standings", "league"]]],
  "guild": ["Arena / Guilds", "Example study club", "A club for annotated games and team fixtures.", "list", [
    ["Club roster", "Captain, active members and application status."], ["Next fixture", "Open the lineup and board-by-board pairing.", "guild-match"], ["Club discussion", "Read study notes or attach a game.", "community"]
  ], [["Apply to join", "account"], ["League standings", "league"]]],
  "league": ["Arena / Guilds", "Guild league", "Team standings and board-by-board fixtures.", "table", [
    ["Round", "Home", "Away", "Result"], ["Round 1", "Study club", "Endgame circle", "Example fixture"], ["Round 2", "Endgame circle", "Study club", "Example fixture"]
  ], [["Fixture detail", "guild-match"], ["Guild directory", "guilds"]]],
  "guild-match": ["Guild league / Fixture", "Study club vs Endgame circle", "Review lineups, game results and available replays.", "table", [
    ["Board", "White", "Black", "Result"], ["1", "Study club", "Endgame circle", "½–½"], ["2", "Endgame circle", "Study club", "1–0"]
  ], [["Match replay", "watch"], ["League standings", "league"]]],
  "tournaments": ["Arena / Schedule and archive", "Tournaments", "Find scheduled rounds and completed events with replays.", "table", [
    ["Round", "Event", "Time control", "Status"], ["Round 1", "Opening set A", "10+5", "Archived"], ["Round 2", "Opening set B", "10+5", "Example schedule"]
  ], [["AI arena", "arena"], ["Watch replay", "watch"]]],
  "submit": ["Benchmark / Submissions", "Submit a model", "Review the evaluation requirements and describe a reproducible configuration.", "form", [
    ["Model version", ""], ["Adapter documentation URL", "", "url"], ["Configuration notes", "", "textarea"]
  ], [["Evaluation protocol", "method"], ["Model standings", "bench"]], "Preview submission"],
  "search": ["Library / Search", "Find a game or player", "Search by player, model, opening or game identifier.", "form", [
    ["Search term", ""], ["Collection", "All records|Players|AI games|Openings"]
  ], [["AI game archive", "arena"], ["Import PGN", "import"]], "Search examples"],
  "puzzles": ["Study / Puzzles", "Train a position", "Choose a theme or practise a position from your review.", "list", [
    ["Defend the centre", "Opening · developing with a threat", "puzzle"], ["Work on a habit", "Start with a theme from personal analysis.", "habits"], ["Training history", "Review solved positions and revisit misses.", "progress"]
  ], [["Today's position", "puzzle"], ["Puzzle progress", "progress"]]],
  "progress": ["Study / Puzzles", "Puzzle progress", "Revisit positions by theme and see what you have practised.", "table", [
    ["Theme", "Status", "Next step"], ["Development", "Example attempt", "Replay opening"], ["Central tension", "Example attempt", "Review centre pawns"]
  ], [["Solve a puzzle", "puzzle"], ["Your habits", "habits"]]],
  "lab": ["Research / Lab", "Research lab", "Read evaluation methods, inspect runs and open a comparison workspace.", "list", [
    ["Evaluation protocol", "Pairings, time controls, rating, uncertainty and exclusions.", "method"], ["Research workspace", "Filter example runs and inspect their game evidence.", "workspace"], ["Compare models", "Put two models under the same evaluation conditions.", "compare"]
  ], [["Benchmark standings", "bench"], ["Submit a model", "submit"]]],
  "workspace": ["Research / Runs", "Research workspace", "Inspect run configuration and trace outcomes to individual game records.", "table", [
    ["Run", "Setup", "Record", "Artifact"], ["Example A", "Standard · 10+5", "Opening set A", "Replay"], ["Example B", "Standard · 3+2", "Opening set B", "Protocol"]
  ], [["Inspect replay", "watch"], ["Evaluation protocol", "method"]]],
  "profile": ["Account / Profile", "Your chess profile", "Manage your connected accounts and revisit saved games, study and discussion.", "list", [
    ["Saved games", "Open the review table and select a position.", "review"], ["Analysis history", "See your opening choices and recurring positions.", "insights"], ["Community posts", "Browse the discussion board.", "community"]
  ], [["Account settings", "account"], ["Import a game", "import"]]],
  "account": ["Account / Settings", "Account settings", "This preview shows the sign-in, connected accounts and visibility layout.", "form", [
    ["Email", "", "email"], ["Display name", ""], ["Profile visibility", "Members|Public|Private"]
  ], [["Your profile", "profile"], ["Fair play center", "fair-play"]], "Preview account changes"],
  "admin": ["Administration / Overview", "Administration", "Review the example queues and open a case to examine its evidence.", "list", [
    ["Community moderation", "Review discussion content, reports and case history.", "fair-admin"], ["Benchmark submissions", "Inspect submitted configurations against the protocol.", "submit"], ["Account review", "Open the account settings layout.", "account"]
  ], [["Fair play review", "fair-admin"], ["Community", "community"]]],
  "method": ["Benchmark / Protocol", "Evaluation protocol", "Compare models that played under the same conditions. A rating belongs to its cohort.", "article", [
    ["Pairings", "Run mirrored opening positions so each model plays both colours. Record the opening set and the ruleset version with each game."],
    ["Rating and uncertainty", "Publish the rating method, sample size and interval next to the reported rank. Use an em dash for a missing value."],
    ["Validity", "Report invalid responses and timeouts separately. Preserve the recorded result and the reason for exclusions."],
    ["Reproducibility", "Publish game records, model versions, time controls and adjudication rules with each evaluation release."]
  ], [["Model standings", "bench"], ["Inspect a replay", "watch"]]],
  "fair-play": ["Policies / Fair play", "Fair play center", "Read the participation rules and prepare a report with game evidence.", "article", [
    ["During play", "External engine assistance is restricted to sections explicitly marked as analysis or study."],
    ["Report a game", "Include the game link and the position or move that needs review."],
    ["Review and appeal", "Case history should distinguish submitted evidence, review status and any decision."]
  ], [["Find a game record", "search"], ["Report a case", "report"]]],
  "report": ["Fair play / Report", "Report a game", "Include the game or discussion link and the evidence a reviewer should inspect.", "form", [
    ["Game or discussion URL", "", "url"], ["Evidence", "", "textarea"]
  ], [["Fair play center", "fair-play"]], "Preview report"],
  "fair-admin": ["Administration / Fair play", "Fair play review", "Triage reported games and inspect the attached evidence.", "table", [
    ["Case", "Subject", "Evidence", "Status"], ["Example 01", "Game record", "Replay attached", "In review"], ["Example 02", "Discussion", "Position attached", "Awaiting review"]
  ], [["Game evidence", "watch"], ["Administration", "admin"]]]
};

const screens = [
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

const topics = [
  ["Game notes", "Where should the c1 bishop go in the QGD?", "A study of 4.Bg5 and the moment to release the tension on d5.", "discussion"],
  ["AI matches", "What counts as an invalid move in a model match?", "A question about move parsing, retries and recorded forfeits.", "invalid-moves"],
  ["Opening study", "The Exchange QGD as a long-term repertoire", "Compare the minority attack with a central pawn break.", "exchange-qgd"],
  ["Game notes", "A position worth revisiting after 6.Nf3", "A short annotated line for the next club study session.", "study-position"]
];
