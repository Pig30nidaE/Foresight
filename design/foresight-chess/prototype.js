const $ = (selector, root = document) => root.querySelector(selector);
const html = (value = "") => String(value).replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));
const query = new URLSearchParams(location.search);
const scene = query.get("view") || "home";
const state = { ply: ["openings","puzzle"].includes(scene) ? 4 : 12, flipped: false, watchTab: scene === "openings" ? "Opening lines" : "Moves", openingRating: "All ratings", cohort: "Rapid 10+5", sort: "rank", topic: "All topics", search: "", mode: "replay", timer: null };
const link = (name, page, classes = "") => `<a class="${classes}" href="?view=${page}">${name}</a>`;
const arrow = '<span aria-hidden="true">→</span>';
const go = (name, page, classes = "text-link") => link(`${name} ${arrow}`, page, classes);
const note = name => `<span class="caption">${name}</span>`;
const marker = label => `<span class="eyebrow">${label}</span>`;
const title = (label, name, description = "") => `<div class="page-title">${marker(label)}<h1>${name}</h1>${description ? `<p>${description}</p>` : ""}</div>`;
const icon = (name, size = 20) => {
  const shapes = {
    chevron: '<path d="m9 5 7 7-7 7"/>', back: '<path d="m15 5-7 7 7 7"/>',
    first: '<path d="M5 5v14m12-14-7 7 7 7"/>', last: '<path d="M19 5v14M7 5l7 7-7 7"/>',
    flip: '<path d="M4 8h15l-4-4M20 16H5l4 4"/>',
    menu: '<path d="M4 8h16M4 16h16"/>', close: '<path d="m5 5 14 14M19 5 5 19"/>',
    play: '<path d="m8 5 11 7-11 7z" fill="currentColor" stroke="none"/>',
    pause: '<path d="M9 5v14m6-14v14"/>',
    download: '<path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4"/>',
    search: '<circle cx="10.6" cy="10.6" r="5.6"/><path d="m15 15 5 5"/>'
  };
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="square" stroke-linejoin="miter" aria-hidden="true">${shapes[name]}</svg>`;
};
const pixelMasks = {
  n: [
    ".......##.......","......###.......",".....#####......","....########....",
    "...##########...","..####.#######..",".#####.#######..",".##############.",
    ".#####.########.","..#...#########.",".....##########.","....###########.",
    "...############.","...############.","..#############.",".###############"
  ],
  k: [
    ".......##.......",".....######.....",".......##.......","..##...##...##..",
    ".####..##..####.",".######..######.","..############..","...##########...",
    "....########....",".....######.....",".....######.....","....########....",
    "....########....","...##########...","..############..",".##############."
  ],
  q: [
    ".......##.......","..##...##...##..","..##...##...##..","...#...##...#...",
    ".#..#..##..#..#.",".##.##.##.##.##.","..############..","...##########...",
    "...##########...","....########....",".....######.....",".....######.....",
    "....########....","...##########...","..############..",".##############."
  ],
  r: [
    "...##.##.##.....","...##.##.##.....","...########.....","...########.....",
    "....######......",".....####.......",".....####.......",".....####.......",
    ".....####.......",".....####.......","....######......","....######......",
    "...########.....","...########.....","..##########....",".############..."
  ],
  b: [
    ".......##.......","......####......",".....#####......","....#####.#.....",
    "....####.###....","....###.####....",".....######.....","......####......",
    ".......##.......",".....######.....","......####......","......####......",
    ".....######.....","....########....","...##########...","..############.."
  ],
  p: [
    "................","................",".......##.......","......####......",
    ".....######.....",".....######.....","......####......",".....######.....",
    "......####......","......####......",".....######.....",".....######.....",
    "....########....","....########....","...##########...","..############.."
  ]
};
const paths = Object.fromEntries(Object.entries(pixelMasks).map(([name, grid]) => [name, grid.map((row, y) =>
  Array.from(row, (value, x) => value === "#" ? `M${x} ${y}h1v1h-1z` : "").join("")).join("")]));
function pixel(name, className = "") {
  const white = name === name.toUpperCase();
  const path = paths[name.toLowerCase()];
  return `<svg class="pixel ${className} ${white ? "white-piece" : "black-piece"}" viewBox="-1 -1 18 18" aria-hidden="true" shape-rendering="crispEdges"><path d="${path}"/></svg>`;
}
const brand = () => `<a class="brand" href="?view=home"><span class="brand-mark">${pixel("n")}</span><span>Foresight<span class="brand-chess"> Chess</span></span></a>`;
const moves = [
  ["d4","d2","d4"],["d5","d7","d5"],["c4","c2","c4"],["e6","e7","e6"],
  ["Nc3","b1","c3"],["Nf6","g8","f6"],["Bg5","c1","g5"],["Be7","f8","e7"],
  ["e3","e2","e3"],["O-O","e8","g8",["h8","f8"]],["Nf3","g1","f3"],["h6","h7","h6"],
  ["Bh4","g5","h4"],["b6","b7","b6"],["cxd5","c4","d5"],["Nxd5","f6","d5"],
  ["Bxe7","h4","e7"],["Qxe7","d8","e7"]
];
const moveNotes = {
  0: "White begins with a central pawn. Follow with 1…d5 to reach the Queen’s Gambit structure.",
  4: "Black supports d5 with 2…e6. The pawn on c4 still challenges the centre.",
  7: "4.Bg5 pins the f6 knight to the queen. Black breaks the pin with 4…Be7.",
  10: "Black castles. White can develop the g1 knight before choosing how to resolve the central tension.",
  12: "6…h6 asks the bishop on g5 to choose between retaining the pin and giving up the bishop pair.",
  16: "After the exchange on d5, compare how the two sides can use the central files.",
  18: "The queen recaptures on e7. This is the final position of the opening excerpt."
};
const files = "abcdefgh";
function position(ply) {
  const map = {};
  Array.from("rnbqkbnr").forEach((piece, index) => {
    map[files[index] + "8"] = piece;
    map[files[index] + "7"] = "p";
    map[files[index] + "2"] = "P";
    map[files[index] + "1"] = piece.toUpperCase();
  });
  const movePiece = (from, to) => {
    map[to] = map[from];
    delete map[from];
  };
  moves.slice(0, ply).forEach(([, from, to, rook]) => {
    movePiece(from, to);
    if (rook) movePiece(...rook);
  });
  return map;
}
const pieceNames = { n: "knight", p: "pawn", b: "bishop", r: "rook", k: "king", q: "queen" };
function board(ply, flipped = false, compact = false) {
  const squares = position(ply);
  const ranks = flipped ? [1,2,3,4,5,6,7,8] : [8,7,6,5,4,3,2,1];
  const letters = Array.from(flipped ? "hgfedcba" : files);
  const changed = moves[ply - 1]?.slice(1,3) ?? [];
  const squaresHtml = ranks.flatMap((rank, row) => letters.map((file, col) => {
    const square = file + rank;
    const piece = squares[square];
    return `<span class="square ${(row + col) % 2 ? "dark" : "light"} ${changed.includes(square) ? "marked" : ""}">${col === 0 ? `<span class="rank">${rank}</span>` : ""}${row === 7 ? `<span class="file">${file}</span>` : ""}${piece ? pixel(piece) : ""}</span>`;
  })).join("");
  const described = Object.entries(squares).map(([square, piece]) => `${square} ${piece === piece.toUpperCase() ? "white" : "black"} ${pieceNames[piece.toLowerCase()]}`).join(", ");
  return `<div class="chess-board ${compact ? "compact-board" : ""}" role="img" aria-label="${html(`Chess position, ${ply ? "after " + moves[ply - 1][0] : "starting position"}. ${described}`)}">${squaresHtml}</div>`;
}
function masthead() {
  const groups = [
    ["Watch", "arena", ["arena","ai-arena","watch","player-game","lobby","tournaments","guilds","guild","guild-match","league","rankings"]],
    ["Benchmark", "bench", ["bench","model","method","submit","compare","lab","workspace"]],
    ["Study", "study", ["study","review","insights","habits","openings","puzzles","puzzle","progress","import"]],
    ["Club", "community", ["community","discussion"]]
  ];
  $("#header").innerHTML = `<div class="header-inner">${brand()}<nav id="primary" aria-label="Primary navigation">${groups.map(([label, page, pages]) => `<a href="?view=${page}" ${pages.includes(scene) ? 'aria-current="page"' : ""}>${label}</a>`).join("")}<a class="mobile-profile" href="?view=profile">My profile</a></nav><div class="header-tools">${link(icon("search"), "search", "search-link")} ${link("My profile", "profile", "profile-link")} <button class="menu-toggle icon-button" aria-expanded="false" aria-controls="primary" aria-label="Open navigation">${icon("menu")}</button></div></div>`;
  $(".search-link").setAttribute("aria-label", "Find a game or player");
  $(".menu-toggle").addEventListener("click", event => {
    const open = event.currentTarget.getAttribute("aria-expanded") === "true";
    event.currentTarget.setAttribute("aria-expanded", String(!open));
    event.currentTarget.setAttribute("aria-label", open ? "Open navigation" : "Close navigation");
    event.currentTarget.innerHTML = icon(open ? "menu" : "close");
    $("#primary").classList.toggle("expanded", !open);
  });
  $("#footer").innerHTML = `<div class="footer-inner">${brand()}<div class="footer-links"><span>Design prototype · Example data</span>${link("Evaluation protocol", "method")}${link("Fair play", "fair-play")}${link("Screen index", "index")}</div></div>`;
}
function home() {
  return `<div class="shell home">
    <section class="home-hero">
      <div class="hero-text">${marker("Watch · Study · Discuss")}
        <h1>Chess,<br>move <i>by move.</i></h1>
        <p>Watch AI models play, review your own games, and bring a position to the club.</p>
        <div class="action-row">${go("Watch a replay", "watch", "button primary")}${go("Explore benchmarks", "bench")}</div>
      </div>
      <figure class="cover" aria-label="Original Foresight pixel knight on a chess study grid">
        <div class="cover-grid" aria-hidden="true">${Array.from({length:24}, (_, i) => `<span class="tile tile-${i}"></span>`).join("")}</div>
        <span class="cover-index" aria-hidden="true">d4 &nbsp; / &nbsp; d5</span>
        <div class="cover-knight">${pixel("n")}</div>
        <span class="cover-coord" aria-hidden="true">a &emsp; b &emsp; c &emsp; d &emsp; e &emsp; f</span>
        <figcaption>Foresight knight</figcaption>
      </figure>
    </section>
    <section class="home-dispatch" aria-labelledby="dispatch">
      <div class="section-cap"><h2 id="dispatch">From the board</h2>${go("Match archive", "arena")}</div>
      <div class="dispatch-grid">
        <article class="feature-record">${link(board(12, false, true), "watch", "dispatch-board")}<div>
          ${marker("Featured replay · Opening study")}
          <h3>${link("The bishop on g5", "watch")}</h3>
          <p>Follow a Queen’s Gambit Declined through 6…h6 and decide where White’s bishop belongs.</p>
          ${go("Open the replay", "watch")}
        </div></article>
        <div class="dispatch-index">
          <a href="?view=bench"><span>${marker("Benchmark")}<strong>Model standings</strong><small>Rankings, sample size and game records</small></span>${arrow}</a>
          <a href="?view=review"><span>${marker("Study")}<strong>Review a game</strong><small>Stockfish layout and PGN import</small></span>${arrow}</a>
          <a href="?view=community"><span>${marker("Club")}<strong>Find a discussion</strong><small>Games, openings and analysis notes</small></span>${arrow}</a>
        </div>
      </div>
    </section>
    <section class="home-utility" aria-labelledby="more"><div class="section-cap"><h2 id="more">Explore the club</h2></div><div class="utility-links">
    ${go("Play a game", "lobby")}${go("Daily puzzle", "puzzles")}${go("Guild league", "league")}${go("Research lab", "lab")}${go("Tournament schedule", "tournaments")}</div></section>
  </div>`;
}
function moveTable() {
  return `<table class="move-table" aria-label="Move list"><thead><tr><th scope="col">Move</th><th scope="col">White</th><th scope="col">Black</th></tr></thead><tbody>${Array.from({length: moves.length / 2}, (_, index) => {
    const firstPly = index * 2 + 1;
    const cell = ply => `<td><button type="button" data-ply="${ply}" ${state.ply === ply ? 'aria-current="step"' : ""} aria-label="Move ${index + 1}, ${ply % 2 ? "White" : "Black"}, ${moves[ply - 1][0]}">${moves[ply - 1][0]}</button></td>`;
    return `<tr><th scope="row">${index + 1}.</th>${cell(firstPly)}${cell(firstPly + 1)}</tr>`;
  }).join("")}</tbody></table>`;
}
function controls() {
  return `<div class="replay-controls" aria-label="Replay controls">
  <button class="icon-button" data-jump="0" aria-label="First position">${icon("first")}</button>
  <button class="icon-button" data-delta="-1" aria-label="Previous move">${icon("back")}</button>
  <button class="icon-button play-control" data-play aria-label="Play replay">${icon("play")}</button>
  <button class="icon-button" data-delta="1" aria-label="Next move">${icon("chevron")}</button>
  <button class="icon-button" data-jump="18" aria-label="Last position">${icon("last")}</button>
  <button class="icon-button flip" data-flip aria-label="Flip board" aria-pressed="false">${icon("flip")}</button>
  </div>`;
}
const pgn = '[Event "Foresight Opening Study"]\n[Site "Design prototype"]\n[Result "*"]\n[ECO "D55"]\n\n1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Be7 5. e3 O-O 6. Nf3 h6 7. Bh4 b6 8. cxd5 Nxd5 9. Bxe7 Qxe7 *\n';
const pgnLink = () => `<a class="button outline" download="foresight-opening-study.pgn" href="data:application/x-chess-pgn,${encodeURIComponent(pgn)}">${icon("download",16)} PGN</a>`;
function playerNames() {
  if (scene === "watch") return ["Model A", "Model B"];
  return ["White side", "Black side"];
}
function boardStage() {
  const participants = playerNames();
  return `<section class="board-stage" aria-label="Chessboard and replay controls">
    <div id="top-player" class="player-line">${pixel("k")}<strong>${participants[1]}</strong><span>Black</span></div>
    <div id="position">${board(state.ply, state.flipped)}</div>
    <div id="bottom-player" class="player-line">${pixel("K")}<strong>${participants[0]}</strong><span>White</span></div>
    ${controls()}
  </section>`;
}
function replayAside(tabs, description) {
  return `<aside class="replay-aside">
    <div class="panel-tabs" aria-label="Replay information">${tabs.map(tab => `<button type="button" data-replay-tab="${tab}" aria-pressed="${tab === state.watchTab}">${tab}</button>`).join("")}</div>
    ${scene === "review" ? '<div class="engine-strip"><span>Stockfish</span><span>Analysis unavailable · Design preview</span></div>' : ""}
    <div id="replay-panel"></div>
    <div class="position-note" id="position-note" aria-live="polite"></div>
    ${description ?? ""}
  </aside>`;
}
function watch() {
  const review = scene === "review";
  const study = scene === "puzzle" || scene === "openings";
  const player = scene === "player-game";
  const name = review ? "Game review" : scene === "openings" ? "Opening explorer" : player ? "Player game" : scene === "puzzle" ? "Defend the centre" : "AI match replay";
  const label = review ? "Study / Stockfish" : scene === "openings" ? "Study / Opening statistics" : player ? "Arena / Player board" : scene === "puzzle" ? "Study / Puzzle" : "AI arena / Match archive";
  const desc = scene === "openings" ? "Queen’s Gambit Declined · D55" : "Queen’s Gambit Declined · D55 · Opening excerpt";
  return `<div class="shell match-page ${scene === "openings" ? "opening-page" : review ? "review-page" : ""}">
    <div class="split-title">${title(label, name, desc)}<div class="action-row">${review ? go("Import PGN", "import", "button outline") : pgnLink()}</div></div>
    ${scene === "watch" ? `<div class="mode-line"><div class="cohort-tabs" role="group" aria-label="Spectator mode"><button data-match-mode="replay" aria-pressed="true">Replay</button><button data-match-mode="live" aria-pressed="false">Live</button></div><span id="match-status" aria-live="polite">Opening study · Sample PGN</span></div>` : ""}
    <div class="match-grid">${boardStage()}${replayAside(study ? ["Opening lines","Moves"] : review ? ["Moves","Engine","Details"] : player ? ["Moves","Game actions","Chat"] : ["Moves","Telemetry","Details"],
      `<div class="replay-links">${go(review ? "Personal insights" : study ? "Review position" : "Discuss position", review ? "insights" : study ? "review" : "discussion")}${go(player ? "Player lobby" : "Evaluation protocol", player ? "lobby" : "method")}</div>`)}</div>
    <p class="board-foot">${note(review ? "Sample review · Engine service is disconnected in this prototype" : "Illustrative opening record · No live match data")}</p>
  </div>`;
}
const cohortRows = {
  "Rapid 10+5": [
    ["Model A", "Example build A", 1584, 36, 48, "±42"],
    ["Model B", "Example build B", 1542, 33.5, 48, "±45"],
    ["Model C", "Example build C", 1496, 28, 48, "±44"],
    ["Model D", "Example build D", 1461, 25.5, 48, "±47"],
    ["Model E", "Example build E", 1410, 18, 48, "±51"],
    ["Model F", "Example build F", 1372, 13, 48, "±54"]
  ],
  "Blitz 3+2": [
    ["Model C", "Example build C", 1555, 12, 16, "±76"],
    ["Model A", "Example build A", 1503, 9.5, 16, "±80"],
    ["Model D", "Example build D", 1478, 8, 16, "±83"],
    ["Model B", "Example build B", 1449, 6.5, 16, "±88"]
  ],
  "Classical 30+0": []
};
const percent = (part, total) => `${(100 * part / total).toFixed(1)}%`;
function benchmarkRows() {
  const rows = cohortRows[state.cohort].map((row, i) => [...row, i + 1]);
  if (state.sort === "model") rows.sort((a, b) => a[0].localeCompare(b[0]));
  if (state.sort === "games") rows.sort((a, b) => b[4] - a[4] || a[6] - b[6]);
  const heading = (label, key) => `<th scope="col" ${state.sort === key ? `aria-sort="${key === "games" ? "descending" : "ascending"}"` : ""}><button type="button" data-sort="${key}">${label} <span aria-hidden="true">${state.sort === key ? key === "games" ? "↓" : "↑" : "↕"}</span></button></th>`;
  return rows.length ? `<table class="standings"><caption class="sr-only">Example standings for ${state.cohort}</caption><thead><tr>${heading("Rank","rank")}${heading("Model","model")}<th scope="col">Rating <span>±95% CI</span></th><th scope="col">Score</th>${heading("Games","games")}<th scope="col">Record</th></tr></thead><tbody>
    ${rows.map(([model, version, rating, score, games, ci, rank]) => `<tr><td class="standing-rank">${String(rank).padStart(2,"0")}</td><th scope="row">${link(model,`model&model=${encodeURIComponent(model)}&cohort=${encodeURIComponent(state.cohort)}`)}<span class="model-version">${version}</span><span class="score-mobile">${percent(score,games)} score</span></th><td class="rating"><strong>${rating.toLocaleString("en-US")}</strong><span>${ci}</span></td><td class="score">${percent(score,games)}</td><td class="games">${games}</td><td class="record">${go("View", `model&model=${encodeURIComponent(model)}&cohort=${encodeURIComponent(state.cohort)}`)}</td></tr>`).join("")}</tbody></table>`
    : `<div class="empty-state"><h2>No example games for this cohort</h2><p>Switch to Rapid or Blitz to inspect a populated standings table.</p>${go("Read the evaluation protocol", "method")}</div>`;
}
function benchmarkMetrics() {
  return cohortRows[state.cohort].length ? basicTable([
    ["Model", "W–D–L", "ACPL", "Invalid %", "Latency", "Tokens / move", "Cost / game"],
    ...cohortRows[state.cohort].map(([name]) => [name, "—", "—", "—", "—", "—", "—"])
  ]) : "<p>No run records are available in this cohort.</p>";
}
function currentModel() {
  const cohort = Object.hasOwn(cohortRows,query.get("cohort")) ? query.get("cohort") : "Rapid 10+5";
  const rows = cohortRows[cohort];
  const data = rows.find(([name]) => name === query.get("model")) ?? rows[0] ?? cohortRows["Rapid 10+5"][0];
  const [name, version, rating, score, games, ci] = data;
  return `<div class="shell simple-page"><div class="split-title">${title("Benchmark / Model profile",name,version + " · Illustrative data")}<div class="action-row">${go("Compare models","compare","button outline")}</div></div>
    <dl class="benchmark-evidence"><div><dt>Time control</dt><dd>${cohort}</dd></div><div><dt>Rating</dt><dd>${rating} ${ci}</dd></div><div><dt>Games</dt><dd>${games}</dd></div><div><dt>Score</dt><dd>${percent(score,games)}</dd></div></dl>
    <div class="simple-list"><div class="list-row"><div><h2>Opening replay</h2><p>Step through the bundled example game as a reference for the record layout.</p></div>${go("Open","watch")}</div>
    <div class="list-row"><div><h2>Evaluation protocol</h2><p>Review pairing, rating and uncertainty definitions.</p></div>${go("Read","method")}</div></div></div>`;
}
function comparisonData(left, right, cohort) {
  const rows = cohortRows[cohort];
  const a = rows.find(row => row[0] === left) ?? rows[0];
  const b = rows.find(row => row[0] === right) ?? rows[1];
  if (a[0] === b[0]) return '<p class="comparison-empty">Choose two different models.</p>';
  return basicTable([
    ["Metric", a[0], b[0]], ["Version", a[1], b[1]], ["Rating", a[2], b[2]],
    ["95% CI", a[5], b[5]], ["Games", a[4], b[4]], ["Score", percent(a[3],a[4]), percent(b[3],b[4])]
  ]);
}
function comparison() {
  const select = (side, selected) => `<label>${side} model<select name="${side.toLowerCase()}">${cohortRows["Rapid 10+5"].map(([name],i) => `<option ${i === selected ? "selected" : ""}>${name}</option>`).join("")}</select></label>`;
  return `<div class="shell simple-page simple-table">${title("Benchmark / Head to head","Compare models","Review the same time control, rules and opening set for both models.")}
    <form class="comparison-form"><label>Time control<select name="cohort"><option>Rapid 10+5</option><option>Blitz 3+2</option></select></label>${select("First",0)}${select("Second",1)}</form>
    <p class="sample-label">Illustrative dataset</p><div id="compare-table">${comparisonData("Model A","Model B","Rapid 10+5")}</div><div class="related-links">${go("Model standings","bench")}${go("Evaluation protocol","method")}</div></div>`;
}
function bench() {
  return `<div class="shell benchmark-page">
    <div class="split-title">${title("AI benchmark", "Model standings", "Compare chess performance under the same rules, time control and opening set.")}<div class="action-row">${go("Evaluation protocol","method","button outline")}</div></div>
    <div class="cohort-top">
      <div class="cohort-tabs" role="group" aria-label="Time control">${Object.keys(cohortRows).map(name => `<button data-cohort="${name}" type="button" aria-pressed="${name === state.cohort}">${name}</button>`).join("")}</div>
      <span class="sample-label">Illustrative dataset</span>
    </div>
    <dl class="benchmark-evidence"><div><dt>Rules</dt><dd>Standard chess</dd></div><div><dt>Opening set</dt><dd>Mirrored positions</dd></div><div><dt>Release</dt><dd>Design sample</dd></div><div><dt>Score</dt><dd>Win 1 · Draw ½</dd></div></dl>
    <div class="bench-scroll" id="standings" tabindex="0" role="region" aria-label="Benchmark results">${benchmarkRows()}</div>
    <div class="benchmark-foot"><p>Rating and interval values illustrate the layout. Game counts are per model.</p>${go("Compare two models","compare")}</div>
    <details class="metrics"><summary>Run metrics and configuration</summary><p>Use the same release, provider cohort and evaluation configuration before comparing operations metrics. These sample runs have no recorded telemetry.</p><div id="benchmark-metrics">${benchmarkMetrics()}</div></details>
  </div>`;
}
function arena() {
  const aiOnly = scene === "ai-arena";
  return `<div class="shell arena-page">
    <div class="split-title">${title(aiOnly ? "Watch / AI matches" : "Watch and play", aiOnly ? "AI arena" : "The arena", "Find a match to replay, check the schedule, or play a game of your own.")}<div class="action-row">${go("Find an opponent","lobby","button primary")}</div></div>
    <div class="arena-layout">
      <section aria-labelledby="archive"><div class="section-cap"><h2 id="archive">Match archive</h2>${go("Tournament schedule","tournaments")}</div>
        <article class="archive-lead">${link(board(12,false,true),"watch","archive-board")}<div>${marker("Opening excerpt · D55")}<h3>${link("Model A vs Model B","watch")}</h3><p>Queen’s Gambit Declined · 9 moves</p>${go("Watch replay","watch")}</div></article>
        <div class="list-row">${go("AI model standings","bench")}<span>Compare the same time control</span></div>
      </section>
      <aside><div class="section-cap"><h2>Play</h2></div><div class="side-list">${go("Player matchmaking","lobby")}${go("Player rankings","rankings")}${go("Guild directory","guilds")}${go("Guild league","league")}${go("AI archive","ai-arena")}</div></aside>
    </div>
  </div>`;
}
function topicRows() {
  const active = topics.filter(([type,name,description]) => 
    (state.topic === "All topics" || type === state.topic) && 
    (!state.search || [type,name,description].some(part => part.toLowerCase().includes(state.search))));
  if (!active.length) return '<div class="empty-state"><h2>No matching discussions</h2><p>Try a different topic or search term.</p></div>';
  return active.map(([type, name, desc, id], index) => `<article class="topic-row">
    ${index === 0 && type === "Game notes" ? `<a class="topic-thumb" href="?view=discussion&topic=${id}" aria-label="Open discussion: ${html(name)}">${board(12,false,true)}</a>` : ""}
    <div>${marker(type)}<h3><a href="?view=discussion&topic=${id}">${name}</a></h3><p>${desc}</p></div><a class="topic-arrow" href="?view=discussion&topic=${id}" aria-label="Read: ${html(name)}">${arrow}</a>
  </article>`).join("");
}
function community() {
  return `<div class="shell community-page">
    <div class="split-title">${title("The club", "The discussion board", "Study a position, ask a question, or share a game with the club.")}<div class="action-row"><button class="button primary" data-write>New discussion ${arrow}</button></div></div>
    <div class="club-grid"><section>
      <label class="topic-search">${icon("search",18)}<span class="sr-only">Search discussions</span><input id="topic-search" type="search" placeholder="Search discussions"></label>
      <div class="cohort-tabs" role="group" aria-label="Filter discussions">${["All topics",...new Set(topics.map(([name]) => name))].map(name => `<button data-topic="${name}" type="button" aria-pressed="${state.topic === name}">${name}</button>`).join("")}</div>
      <div id="topics" aria-live="polite">${topicRows()}</div>
    </section><aside class="club-side">
      <div class="section-cap"><h2>Study together</h2></div>
      <p>Attach a PGN or link to a replay so readers can follow the position you’re discussing.</p>
      <div class="side-list">${go("Find a game","search")}${go("Import a PGN","import")}${go("Fair play center","fair-play")}</div>
      <span class="caption">Example threads</span>
    </aside></div>
  </div>`;
}
function discussion() {
  const params = new URLSearchParams(location.search);
  const [type, name, desc, id] = topics.find(topic => topic[3] === params.get("topic")) ?? topics[0];
  const gameNote = id === "discussion" || id === "study-position";
  return `<div class="shell discussion-page">
    ${title("The club / " + type, name, desc)}
    <div class="thread-grid"><section>
      <article class="thread-post"><div class="section-cap"><h2>Opening post</h2><span class="caption">Example club member</span></div>
      <p>${gameNote ? "After 6…h6 I usually play 7.Bh4. White keeps the bishop pair, and the question shifts to how Black resolves the centre. What would make you prefer 7.Bxf6?" : desc}</p>
      ${gameNote ? `<div class="thread-position">${board(12,false,true)}${go("Open the position in replay","watch")}</div>` : go("Read the benchmark evaluation protocol","method")}
      </article>
      <article class="thread-post"><div class="section-cap"><h2>Reply</h2><span class="caption">Example club member</span></div><p>${gameNote ? "I would compare what happens on d5 before choosing. The replay keeps the last move visible while you step through the exchange." : "Linking the underlying record would make it easier for readers to check the claim."}</p></article>
      <button class="button primary" data-write="Reply">Write a reply</button>
    </section><aside class="club-side"><div class="side-list">${go("All discussions","community")}${go("Opening explorer","openings")}${go("Report a thread","report")}</div></aside></div>
  </div>`;
}
function study() {
  const rows = [
    ["Review a game", "Step through a PGN alongside the analysis panel.", "review"],
    ["Your chess in detail", "See personal results, opening choices and saved games.", "insights"],
    ["Recurring positions", "Trace personal habits back to the source games.", "habits"],
    ["Opening explorer", "Explore candidate moves, sample sizes and opening lines.", "openings"],
    ["Puzzles", "Practise a position and revisit solved exercises.", "puzzles"]
  ];
  return `<div class="shell study-page"><div class="split-title">${title("Study", "The analysis desk", "Replay a game, inspect your positions, and set up your next practice session.")}<div class="action-row">${go("Import PGN","import","button primary")}</div></div><div class="study-layout"><div>${rows.map(([name,desc,page]) => `<div class="list-row link-row"><div><h2>${link(name,page)}</h2><p>${desc}</p></div>${go("Open",page)}</div>`).join("")}</div><div class="study-diagram">${pixel("b")}</div></div></div>`;
}
function insights() {
  return `<div class="shell insights-page">
  <div class="split-title">${title("Study / Personal insights", "Your chess in detail", "Review a player’s game history and the positions behind their results.")}<div class="action-row">${go("Find a player","search","button outline")}</div></div>
  <dl class="benchmark-evidence"><div><dt>Source</dt><dd>Sample PGN collection</dd></div><div><dt>Games</dt><dd>12 example games</dd></div><div><dt>Time control</dt><dd>Rapid</dd></div></dl>
  <div class="analysis-layout"><section><div class="section-cap"><h2>Results by colour</h2></div>
  ${[["White",3,1,2],["Black",2,2,2]].map(([label,w,d,l])=>`<div class="bar-entry"><strong>${label}</strong><div class="bar" role="img" aria-label="${w} wins, ${d} draws and ${l} losses"><i style="flex:${w}"></i><i style="flex:${d}"></i><i style="flex:${l}"></i></div><span>${w} W · ${d} D · ${l} L</span></div>`).join("")}
  <div class="section-cap games-heading"><h2>Recent game</h2></div><div class="list-row">${go("Queen’s Gambit Declined","review")}<span>Example opening · D55</span></div></section>
  <aside class="club-side"><div class="section-cap"><h2>What to study</h2></div><p>Open a habit to see the positions and analysis behind it.</p><div class="side-list">${go("Recurring positions","habits")}${go("Opening explorer","openings")}${go("Saved games","profile")}</div></aside></div></div>`;
}
function habits() {
  return `<div class="shell habits-page">
    ${title("Study / Habits", "Recurring positions", "Inspect patterns in past games and open the position behind each observation.")}
    <div class="evidence-detail"><div class="thread-position">${board(12,false,true)}</div><div class="evidence-copy">
      ${marker("Opening · Example observation")}<h2>Deciding when to release central tension</h2>
      <p>Use the source position to compare an early exchange on d5 with keeping the centre intact.</p>
      <dl class="item-data"><div><dt>Evidence</dt><dd>Queen’s Gambit Declined, after 6…h6</dd></div><div><dt>Source</dt><dd>Illustrative replay</dd></div></dl>
      <div class="action-row">${go("Open evidence","review","button primary")}${go("Practise a position","puzzle")}</div>
    </div></div>
    <div class="list-row">${go("Back to personal insights","insights")}</div>
  </div>`;
}
function importer() {
  return `<div class="shell form-page">${title("Study / Import", "Import a game", "Paste a PGN or choose a local PGN file to preview the import flow.")}
    <form class="form-stack" id="pgn-form">
      <label>PGN<textarea name="pgn" rows="8" spellcheck="false" placeholder='[Event "Club game"]'></textarea></label>
      <label>Choose a PGN file <input type="file" name="file" accept=".pgn,text/plain,application/x-chess-pgn"></label>
      <div class="action-row"><button class="button primary">Check PGN</button><button type="button" class="button outline" data-sample-pgn>Use example PGN</button></div>
      <p class="form-feedback" aria-live="polite"></p>
    </form></div>`;
}
function basicTable(rows) {
  return `<div class="bench-scroll" tabindex="0" role="region" aria-label="Example records"><table class="basic-table"><thead><tr>${rows[0].map(item => `<th scope="col">${item}</th>`).join("")}</tr></thead><tbody>${rows.slice(1).map(row => `<tr>${row.map((item,index) => index ? `<td>${item}</td>` : `<th scope="row">${item}</th>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function simple() {
  const [label,name,description,type,rows,links,action] = details[scene];
  const related = `<div class="related-links">${links.map(([text,page]) => go(text,page)).join("")}</div>`;
  const intro = title(label,name,description);
  const inner = {
    board: () => `<div class="match-grid">${boardStage()}${replayAside(["Moves","Details"])}</div>`,
    table: () => `<p class="sample-label">Illustrative records</p>${basicTable(rows)}`,
    list: () => `<div class="simple-list">${rows.map(([heading,summary,page]) => `<div class="list-row"><div><h2>${page ? link(heading,page) : heading}</h2><p>${summary}</p></div>${page ? go("Open",page) : ""}</div>`).join("")}</div>`,
    article: () => `<div class="article-layout"><nav aria-label="Article sections">${rows.map(([heading], i) => `<a href="#section-${i}">${heading}</a>`).join("")}</nav><article>${rows.map(([heading,content],i) => `<section id="section-${i}"><h2>${heading}</h2><p>${content}</p></section>`).join("")}</article></div>`,
    form: () => `<form class="form-stack" id="example-form">${rows.map(([heading,choices,field]) => `<label>${heading}${choices ? `<select required>${choices.split("|").map(choice => `<option>${choice}</option>`).join("")}</select>` : field === "textarea" ? '<textarea rows="4" required></textarea>' : `<input type="${field || "text"}" required>`}</label>`).join("")}<div class="action-row"><button class="button primary">${action}</button></div><p aria-live="polite" class="form-feedback"></p></form>`
  };
  return `<div class="shell simple-page simple-${type}">${intro}${inner[type]()}${related}</div>`;
}
function index() {
  return `<div class="shell screen-index">${title("Design prototype", "Screen index", "All 35 Stitch desktop screen intents, adapted as navigable design views. The same views respond to mobile widths.")}
  <div class="index-list">${screens.map(([n,label,page]) => `<a href="?view=${page}"><span>${n}</span><strong>${label}</strong>${arrow}</a>`).join("")}</div>
  <div class="related-links"><a class="text-link" href="directions.html">Design directions ${arrow}</a></div></div>`;
}
function updatePosition() {
  $("#position").innerHTML = board(state.ply,state.flipped);
  const names = playerNames();
  const side = (white) => `${pixel(white ? "K" : "k")}<strong>${names[white ? 0 : 1]}</strong>${scene === "watch" ? `<span>${white ? "White" : "Black"}</span>` : ""}`;
  $("#top-player").innerHTML = side(state.flipped);
  $("#bottom-player").innerHTML = side(!state.flipped);
  $("[data-flip]").setAttribute("aria-pressed", String(state.flipped));
  const active = moves[state.ply - 1]?.[0];
  const turn = Math.ceil(state.ply / 2);
  const key = Object.keys(moveNotes).map(Number).reverse().find(ply => ply <= state.ply);
  $("#position-note").innerHTML = `${marker(active ? "Position after " + turn + (state.ply % 2 ? ". " : "…") + active : "Starting position")}<p>${moveNotes[key]}</p>`;
  document.querySelectorAll("[data-ply]").forEach(button => {
    if (Number(button.dataset.ply) === state.ply) button.setAttribute("aria-current","step");
    else button.removeAttribute("aria-current");
  });
}
function playback() {
  if (state.timer) {
    clearInterval(state.timer);
    state.timer = null;
  } else {
    if (state.ply === moves.length) changePly(0);
    state.timer = setInterval(() => {
      changePly(state.ply + 1);
      if (state.ply === moves.length) playback();
    }, 850);
  }
  const button = $("[data-play]");
  button.innerHTML = icon(state.timer ? "pause" : "play");
  button.setAttribute("aria-label", state.timer ? "Pause replay" : "Play replay");
}
function matchMode(mode) {
  state.mode = mode;
  if (state.timer) playback();
  const live = mode === "live";
  document.querySelectorAll("[data-match-mode]").forEach(item => item.setAttribute("aria-pressed", String(item.dataset.matchMode === mode)));
  $("#match-status").textContent = live ? "Waiting for a live game · Example state" : "Opening study · Sample PGN";
  document.querySelectorAll(".replay-controls button:not([data-flip]), [data-ply]").forEach(item => {item.disabled = live;});
}
const openingRows = {
  "All ratings": [["3.Nc3",24,13,5,6],["3.Nf3",12,5,2,5]],
  "1600–1999": [["3.Nc3",16,8,3,5],["3.Nf3",7,3,1,3]]
};
function openingStats() {
  const sample = openingRows[state.openingRating];
  return basicTable([["Continuation","Games","W–D–L","White score"],...sample.map(([move,games,wins,draws,losses]) =>
    [move,games,`${wins}–${draws}–${losses}`,percent(wins + draws/2,games)])]);
}
function replayPanel() {
  const opening = `<div class="panel-copy"><h2>Queen’s Gambit Declined</h2><p>D55 · 1.d4 d5 2.c4 e6</p>
    <div class="opening-filters"><label>Rating range<select id="opening-rating">${Object.keys(openingRows).map(group=>`<option ${group === state.openingRating ? "selected" : ""}>${group}</option>`).join("")}</select></label></div>
    <div id="opening-stats">${openingStats()}</div><p class="opening-caption">${note("Illustrative position sample · ½ point for a draw")}</p></div>`;
  const panels = {
    "Moves": moveTable(),
    "Telemetry": `<div class="panel-copy"><h2>Run telemetry</h2><p>Latency, input tokens and validation outcome attach to each recorded half-move.</p>${basicTable([["Field","Recorded"],["Elapsed","—"],["Tokens","—"],["Validation","—"]])}${note("This opening excerpt has no telemetry.")}</div>`,
    "Details": `<div class="panel-copy"><h2>Game record</h2><p>Queen’s Gambit Declined · ECO D55.<br>Opening excerpt through 9…Qxe7.</p><p>The example uses a legal position sequence and has no recorded result.</p>${pgnLink()}</div>`,
    "Engine": `<div class="panel-copy"><h2>Stockfish analysis</h2><p>Engine evaluation, principal variation and suggested moves appear here after analysis.</p>${basicTable([["Engine","Evaluation","Depth"],["Stockfish","—","—"]])}${note("Engine disconnected in this design preview.")}</div>`,
    "Opening lines": opening,
    "Game actions": `<div class="panel-copy"><h2>Game actions</h2><p>Draw offer and resignation use a confirmation step during an active match.</p>${go("Return to matchmaking","lobby")}</div>`,
    "Chat": `<div class="panel-copy"><h2>Game chat</h2><p>Example player messages appear here alongside the board.</p><button class="button outline" data-write="Game chat">Preview a message</button></div>`
  };
  $("#replay-panel").innerHTML = panels[state.watchTab];
  if (state.mode === "live") document.querySelectorAll("[data-ply]").forEach(item => {item.disabled = true;});
  document.querySelectorAll("[data-replay-tab]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.replayTab === state.watchTab)));
}
function changePly(ply) {
  state.ply = Math.max(0, Math.min(moves.length, ply));
  updatePosition();
}
function writeDialog(kind) {
  const dialog = $("#dialog");
  dialog.innerHTML = `<div class="dialog-head"><h2 id="dialog-title">${html(kind)}</h2><button class="icon-button" data-close aria-label="Close editor">${icon("close")}</button></div>
    <form id="draft-form" class="form-stack">
      ${kind === "New discussion" ? '<label>Topic<select><option>Game notes</option><option>AI matches</option><option>Opening study</option></select></label><label>Title<input type="text" required></label>' : ""}
      ${scene === "community" || scene === "discussion" ? '<label>Post as<select><option>Club profile</option><option>Anonymous</option></select></label>' : ""}
      <label>Message<textarea rows="6" required></textarea></label>
      <label>Game link <input type="url" placeholder="https://"></label>
      ${scene === "community" || scene === "discussion" ? '<label>PGN or position image <input type="file" accept=".pgn,image/*"></label>' : ""}
      <div class="action-row"><button class="button primary" type="submit">Preview draft</button></div>
      <p class="form-feedback" aria-live="polite"></p>
    </form>`;
  dialog.showModal();
}
const views = {
  home, watch, bench, arena, "ai-arena":arena, review:watch, openings:watch, "player-game":watch, puzzle:watch,
  community, discussion, study, insights, habits, import:importer, model:currentModel, compare:comparison, index
};

masthead();
const render = views[scene] || (details[scene] ? simple : index);
$("#main").innerHTML = render();
const heading = $("h1");
if (heading) document.title = `Foresight Chess · ${heading.textContent.replace(/,+/g, ", ").trim()}`;
if ($("#position")) {
  replayPanel();
  updatePosition();
  $(".board-stage").addEventListener("keydown", event => {
    if (state.mode === "live" || (event.key !== "ArrowRight" && event.key !== "ArrowLeft")) return;
    changePly(state.ply + (event.key === "ArrowRight" ? 1 : -1));
    event.preventDefault();
  });
}
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if ("play" in data) playback();
  if (data.matchMode) matchMode(data.matchMode);
  if (data.ply) changePly(Number(data.ply));
  if (data.jump) changePly(Number(data.jump));
  if (data.delta) changePly(state.ply + Number(data.delta));
  if ("flip" in data) {
    state.flipped = !state.flipped;
    updatePosition();
  }
  if (data.replayTab) {
    state.watchTab = data.replayTab;
    replayPanel();
  }
  if (data.cohort) {
    state.cohort = data.cohort;
    document.querySelectorAll("[data-cohort]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
    $("#standings").innerHTML = benchmarkRows();
    $("#benchmark-metrics").innerHTML = benchmarkMetrics();
  }
  if (data.sort) {
    state.sort = data.sort;
    $("#standings").innerHTML = benchmarkRows();
    $(`[data-sort="${data.sort}"]`)?.focus();
  }
  if (data.topic) {
    state.topic = data.topic;
    document.querySelectorAll("[data-topic]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
    $("#topics").innerHTML = topicRows();
  }
  if ("write" in data) writeDialog(data.write || "New discussion");
  if ("close" in data) $("#dialog").close();
  if ("samplePgn" in data) $("#pgn-form textarea").value = pgn;
});
document.addEventListener("submit", async event => {
  const form = event.target;
  if (!["pgn-form","draft-form","example-form"].includes(form.id)) return;
  event.preventDefault();
  const feedback = $(".form-feedback",form);
  if (form.id === "pgn-form") {
    const file = form.elements.file.files[0];
    const text = (file ? await file.text() : form.elements.pgn.value).trim();
    feedback.innerHTML = /\b1\s*\./.test(text)
      ? `Example input accepted. ${go("Open the bundled replay","review")}`
      : "Enter a PGN with move notation, or choose Use example PGN.";
    return;
  }
  if (form.id === "draft-form") {
    feedback.textContent = "Draft preview is ready. Nothing has been posted.";
    return;
  }
  feedback.innerHTML = scene === "search" ? `Example result · ${go("Queen’s Gambit Declined","watch")}` : "Example action validated in this preview.";
});

document.addEventListener("input", event => {
  if (event.target.id !== "topic-search") return;
  state.search = event.target.value.trim().toLowerCase();
  $("#topics").innerHTML = topicRows();
});
document.addEventListener("change", event => {
  if (event.target.id === "opening-rating") {
    state.openingRating = event.target.value;
    $("#opening-stats").innerHTML = openingStats();
  }
  const form = event.target.closest(".comparison-form");
  if (!form) return;
  const {cohort, first, second} = form.elements;
  if (event.target === cohort) {
    for (const [index, select] of [first, second].entries()) {
      select.innerHTML = cohortRows[cohort.value].map(([name],i) => `<option ${i === index ? "selected" : ""}>${name}</option>`).join("");
    }
  }
  $("#compare-table").innerHTML = comparisonData(first.value,second.value,cohort.value);
});
