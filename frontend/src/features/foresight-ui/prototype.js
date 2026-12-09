import { boardTopics, mobileScreens, protocol, screens, topics } from "./content.js";
import { hrefFor } from "./routes.js";
import { uiMarkup, uiText } from "./language.js";
import { collectionViews, bindCollectionViews } from "./collections.js";

export function createForesight(scene, query, locale = "en") {
  let container;
  const $ = (selector, root = container) => root.querySelector(selector);
  const all = (selector, root = container) => root.querySelectorAll(selector);
  const tr = (message) => uiText(message,locale);
  const paint = (element, markup) => { element.innerHTML = uiMarkup(markup,locale); };
  const html = (value = "") => String(value).replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[char]));
  const state = { ply: ["openings","puzzle"].includes(scene) ? 4 : 12, flipped: false, watchTab: scene === "openings" ? "Opening lines" : "Moves", openingRating: "All ratings", cohort: "Rapid 10+5", sort: "rank", release: "Example release", provider: "All providers", configuration: "Zero-tool FEN", topic: "All topics", search: "", mode: "replay", timer: null };
  const link = (name, page, classes = "") => `<a class="${classes}" href="${hrefFor(page)}">${name}</a>`;
  const arrow = '<svg width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M3 10h13m-5-5 5 5-5 5"/></svg>';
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
      down: '<path d="m6 9 6 6 6-6"/>',
      globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18m-9-9c2.6 2.3 4 5.6 4 9s-1.4 6.7-4 9c-2.6-2.3-4-5.6-4-9s1.4-6.7 4-9Z"/>',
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
  const gridPath = (points) => [...points].map(point => {
    const [x,y] = point.split(",").map(Number);
    return `M${x} ${y}h1v1h-1z`;
  }).join("");
  const pieceLibrary = `<svg width="0" height="0" class="piece-library" aria-hidden="true"><defs>${Object.entries(pixelMasks).map(([name, rows]) => {
    const points = new Set(rows.flatMap((row,y) =>
      Array.from(row,(pixel,x) => pixel === "#" ? `${x},${y}` : "").filter(Boolean)));
    const silhouette = new Set(points);
    for (const point of points) {
      const [x,y] = point.split(",").map(Number);
      for (const [dx,dy] of [[-1,0],[0,-1],[1,0],[0,1]]) silhouette.add(`${x+dx},${y+dy}`);
    }
    return `<path id="foresight-piece-${name}" d="${gridPath(points)}"/><path id="foresight-outline-${name}" d="${gridPath(silhouette)}"/>`;
  }).join("")}</defs></svg>`;
  function pixel(name, className = "") {
    const white = name === name.toUpperCase();
    const symbol = name.toLowerCase();
    return `<svg class="pixel ${className} ${white ? "white-piece" : "black-piece"}" viewBox="-1 -1 18 18" aria-hidden="true" shape-rendering="crispEdges">${white ? `<use class="piece-outline" href="#foresight-outline-${symbol}"/>` : ""}<use href="#foresight-piece-${symbol}"/></svg>`;
  }
  const brand = () => `<a class="brand" href="${hrefFor("home")}"><span class="brand-mark">${pixel("n")}</span><span>Foresight<span class="brand-chess"> Chess</span></span></a>`;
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
    13: "The bishop retreats to h4 and keeps the f6 knight pinned to the queen.",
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
    return drawBoard(position(ply), flipped, compact, ply ? moves[ply - 1].slice(1,3) : [], ply ? "after " + moves[ply - 1][0] : "starting position");
  }
  function boardFromFen(fen, label) {
    const squares = {};
    fen.split("/").forEach((row,index) => {
      let column = 0;
      for (const piece of row) {
        if (/^[1-8]$/.test(piece)) column += Number(piece);
        else squares[files[column++] + (8 - index)] = piece;
      }
    });
    return drawBoard(squares, false, false, [], label);
  }
  function drawBoard(squares, flipped, compact, changed, description) {
    const ranks = flipped ? [1,2,3,4,5,6,7,8] : [8,7,6,5,4,3,2,1];
    const letters = Array.from(flipped ? "hgfedcba" : files);
    const squaresHtml = ranks.flatMap((rank, row) => letters.map((file, col) => {
      const square = file + rank;
      const piece = squares[square];
      return `<span class="square ${(row + col) % 2 ? "dark" : "light"} ${changed.includes(square) ? "marked" : ""}">${col === 0 ? `<span class="rank">${rank}</span>` : ""}${row === 7 ? `<span class="file">${file}</span>` : ""}${piece ? pixel(piece) : ""}</span>`;
    })).join("");
    const described = Object.entries(squares).map(([square, piece]) => `${square} ${piece === piece.toUpperCase() ? "white" : "black"} ${pieceNames[piece.toLowerCase()]}`).join(", ");
    return `<div class="chess-board ${compact ? "compact-board" : ""}" role="img" aria-label="${html(`Chess position, ${description}. ${described}`)}">${squaresHtml}</div>`;
  }
  function footerMarkup() {
    return `<div class="footer-inner">${brand()}<div class="footer-links">${link("Design gallery", "index")}</div></div>`;
  }
  function home() {
    const heading = locale === "ko" ? "체스,<br><i>한 수씩.</i>" : "Chess,<br>move <i>by move.</i>";
    return `<div class="shell home">
      <section class="home-hero">
        <div class="hero-text">${marker("Watch · Study · Discuss")}
          <h1>${heading}</h1>
          <p>Watch AI models play, review your own games, and share a position in the forum.</p>
          <div class="action-row"><a class="button primary" href="/arena">AI matches ${arrow}</a><a class="text-link" href="/game-analysis">Review a game ${arrow}</a></div>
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
        <div class="section-cap"><h2 id="dispatch">From the board</h2><a class="text-link" href="/arena">AI matches ${arrow}</a></div>
        <div class="dispatch-grid">
          <article class="feature-record">${link(board(12, false, true), "watch", "dispatch-board")}<div>
            ${marker("Sample replay · Opening study")}
            <h3>${link("The bishop on g5", "watch")}</h3>
            <p>Follow a Queen’s Gambit Declined through 6…h6 and decide where White’s bishop belongs.</p>
            ${go("Open the replay", "watch")}
          </div></article>
          <div class="dispatch-index">
            <a href="/arena/compare"><span>${marker("Arena")}<strong>Compare models</strong><small>Play a paired opening with colours reversed</small></span>${arrow}</a>
            <a href="/game-analysis"><span>${marker("Study")}<strong>Review a game</strong><small>Quick review and in-depth Stockfish analysis</small></span>${arrow}</a>
            <a href="/forum"><span>${marker("Forum")}<strong>Find a discussion</strong><small>Games, openings and analysis notes</small></span>${arrow}</a>
          </div>
        </div>
      </section>
      <section class="home-utility" aria-labelledby="more"><div class="section-cap"><h2 id="more">Explore Foresight</h2></div><div class="utility-links">
      <a class="text-link" href="/dashboard">Player records ${arrow}</a><a class="text-link" href="/opening-tier">Opening explorer ${arrow}</a>${go("Design gallery", "index")}</div></section>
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
    return `<div class="shell match-page ${scene === "openings" ? "opening-page" : review ? "review-page" : scene === "watch" ? "spectator-page" : ""}">
      <div class="split-title">${title(label, name, desc)}<div class="action-row">${review ? go("Import PGN", "import", "button outline") : pgnLink()}</div></div>
      ${scene === "watch" ? `<div class="mode-line"><div class="cohort-tabs" role="group" aria-label="Spectator mode"><button data-match-mode="replay" aria-pressed="true">Replay</button><button data-match-mode="live" aria-pressed="false">Live</button></div><span id="match-status" aria-live="polite">Opening study · Sample PGN</span></div>` : ""}
      <div class="match-grid">${boardStage()}${replayAside(study ? ["Opening lines","Moves"] : review ? ["Moves","Engine","Details"] : player ? ["Moves","Game actions","Chat","Match states"] : ["Moves","Telemetry","Details"],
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
    const rows = filteredCohort();
    if (state.sort === "model") rows.sort((a, b) => a[0].localeCompare(b[0]));
    if (state.sort === "games") rows.sort((a, b) => b[4] - a[4] || a[6] - b[6]);
    const heading = (label, key) => `<th scope="col" ${state.sort === key ? `aria-sort="${key === "games" ? "descending" : "ascending"}"` : ""}><button type="button" data-sort="${key}">${label} <span aria-hidden="true">${state.sort === key ? key === "games" ? "↓" : "↑" : "↕"}</span></button></th>`;
    return rows.length ? `<table class="standings"><caption class="sr-only">Example standings for ${state.cohort}</caption><thead><tr>${heading("Rank","rank")}${heading("Model","model")}<th scope="col">Rating <span>±95% CI</span></th><th scope="col">Score</th>${heading("Games","games")}<th scope="col">Record</th></tr></thead><tbody>
      ${rows.map(([model, version, rating, score, games, ci, rank]) => `<tr><td class="standing-rank">${String(rank).padStart(2,"0")}</td><th scope="row">${link(model,`model&model=${encodeURIComponent(model)}&cohort=${encodeURIComponent(state.cohort)}`)}<span class="model-version">${version}</span><span class="score-mobile">${percent(score,games)} score</span></th><td class="rating"><strong>${rating.toLocaleString("en-US")}</strong><span>${ci}</span></td><td class="score">${percent(score,games)}</td><td class="games">${games}</td><td class="record">${go("View", `model&model=${encodeURIComponent(model)}&cohort=${encodeURIComponent(state.cohort)}`)}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty-state"><h2>No example games for this selection</h2><p>Choose Rapid or Blitz and the example release to inspect a populated standings table.</p>${go("Read the evaluation protocol", "method")}</div>`;
  }
  function filteredCohort() {
    if (state.release !== "Example release" || state.configuration !== "Zero-tool FEN") return [];
    return cohortRows[state.cohort].map((row,index)=>[...row,index+1]).filter((_,index)=>
      state.provider === "All providers" || (state.provider === "Group A" ? index % 2 === 0 : index % 2 === 1));
  }
  function benchmarkMetrics() {
    const rows = filteredCohort();
    return rows.length ? basicTable([
      ["Model", "W–D–L", "ACPL", "Invalid %", "Latency", "Tokens / move", "Cost / game"],
      ...rows.map(([name]) => [name, "—", "—", "—", "—", "—", "—"])
    ]) : "<p>No run records are available in this cohort.</p>";
  }
  function currentModel() {
    const cohort = Object.hasOwn(cohortRows,query.get("cohort")) ? query.get("cohort") : "Rapid 10+5";
    const rows = cohortRows[cohort];
    const data = rows.find(([name]) => name === query.get("model")) ?? rows[0] ?? cohortRows["Rapid 10+5"][0];
    const [name, version, rating, score, games, ci] = data;
    return `<div class="shell simple-page"><div class="split-title">${title("Benchmark / Model profile",name,version + " · Illustrative data")}<div class="action-row">${go("Compare models","compare","button outline")}</div></div>
      <dl class="benchmark-evidence"><div><dt>Time control</dt><dd>${cohort}</dd></div><div><dt>Rating</dt><dd>${rating} ${ci}</dd></div><div><dt>Games</dt><dd>${games}</dd></div><div><dt>Score</dt><dd>${percent(score,games)}</dd></div></dl>
      <div class="view-columns model-history">
        <section><div class="section-cap"><h2>Release history</h2>${note("Sample run")}</div>
          ${basicTable([["Release","Time control","Rating","Games"],["Example release",cohort,rating,games]])}
          <div class="section-cap"><h2>Match evidence</h2></div><div class="list-row"><div><h3>Opening replay</h3><p>Open the bundled game to see the linked record design.</p></div>${go("Open","watch")}</div>
          <div class="list-row"><div><h3>Rating and phase metrics</h3><p>No colour or phase breakdown is recorded for the design-only sample.</p></div>${go("Protocol","method")}</div>
        </section>
        <aside class="view-rail"><div class="section-cap"><h2>Evaluation setup</h2></div>
          <dl class="item-data"><div><dt>Rules</dt><dd>Standard chess</dd></div><div><dt>Configuration</dt><dd>Zero-tool FEN</dd></div><div><dt>Opening set</dt><dd>Mirrored positions</dd></div></dl>
          ${go("Model standings","bench")}${go("Compare models","compare")}
        </aside>
      </div></div>`;
  }
  function comparisonData(left, right, third, cohort) {
    const rows = cohortRows[cohort];
    const models = [left,right,third].filter(Boolean).map(name=>rows.find(row=>row[0]===name)).filter(Boolean);
    if (new Set(models.map(model=>model[0])).size !== models.length) return '<p class="comparison-empty" role="status">Choose different models.</p>';
    const metric = (label, get) => [label,...models.map(get)];
    return basicTable([
      metric("Metric", model=>model[0]), metric("Version", model=>model[1]), metric("Rating", model=>model[2]),
      metric("95% CI", model=>model[5]), metric("Games", model=>model[4]), metric("Score",model=>percent(model[3],model[4])),
      metric("ACPL",()=>"—"), metric("Latency",()=>"—")
    ]);
  }
  function comparisonOptions(cohort, selected, optional = false) {
    const none = optional ? '<option value="">No third model</option>' : "";
    return none + cohortRows[cohort].map(([name])=>`<option value="${name}" ${name === selected ? "selected" : ""}>${name}</option>`).join("");
  }
  function comparison() {
    const select = (side, selected, optional = false) => `<label>${side} model<select name="${side.toLowerCase()}">${comparisonOptions("Rapid 10+5",selected,optional)}</select></label>`;
    return `<div class="shell simple-page simple-table">${title("Benchmark / Head to head","Compare models","Review the same time control, rules and opening set across up to three models.")}
      <form class="comparison-form"><label>Time control<select name="cohort"><option value="Rapid 10+5">Rapid 10+5</option><option value="Blitz 3+2">Blitz 3+2</option></select></label>${select("First","Model A")}${select("Second","Model B")}${select("Third","Model C",true)}</form>
      <p class="sample-label">Illustrative dataset</p><div id="compare-table">${comparisonData("Model A","Model B","Model C","Rapid 10+5")}</div><div class="related-links">${go("Model standings","bench")}${go("Evaluation protocol","method")}</div></div>`;
  }
  function bench() {
    return `<div class="shell benchmark-page">
      <div class="split-title">${title("AI benchmark", "Model standings", "Compare chess performance under the same rules, time control and opening set.")}<div class="action-row">${go("Evaluation protocol","method","button outline")}</div></div>
      <div class="cohort-top">
        <div class="cohort-tabs" role="group" aria-label="Time control">${Object.keys(cohortRows).map(name => `<button data-cohort="${name}" type="button" aria-pressed="${name === state.cohort}">${name}</button>`).join("")}</div>
        <span class="sample-label">Illustrative dataset</span>
      </div>
      <details class="benchmark-filters metrics"><summary>Release, provider and evaluation filters</summary>
        <div class="field-strip">${Object.entries({release:["Example release","Archived release"],provider:["All providers","Group A","Group B"],configuration:["Zero-tool FEN","Tool-assisted"]}).map(([key, values])=>`<label>${key === "configuration" ? "Evaluation configuration" : key[0].toUpperCase()+key.slice(1)}<select data-bench-filter="${key}">${values.map(value=>`<option value="${value}">${value}</option>`).join("")}</select></label>`).join("")}</div>
      </details>
      <dl class="benchmark-evidence"><div><dt>Rules</dt><dd>Standard chess</dd></div><div><dt>Opening set</dt><dd>Mirrored positions</dd></div><div><dt>Release</dt><dd>Design sample</dd></div><div><dt>Score</dt><dd>Win 1 · Draw ½</dd></div></dl>
      <div class="bench-scroll" id="standings" tabindex="0" role="region" aria-label="Benchmark results">${benchmarkRows()}</div>
      <div class="benchmark-foot"><p>Rating and interval values illustrate the layout. Game counts are per model.</p>${go("Compare two models","compare")}</div>
      <details class="metrics"><summary>Run metrics and configuration</summary><p>Use the same release, provider cohort and evaluation configuration before comparing operations metrics. These sample runs have no recorded telemetry.</p><div id="benchmark-metrics">${benchmarkMetrics()}</div></details>
    </div>`;
  }
  function arena() {
    const paths = [
      ["Player Arena", [["Player matchmaking","lobby"],["Player rankings","rankings"]]],
      ["AI Arena", [["AI match archive","ai-arena"],["Model standings","bench"],["Tournament schedule","tournaments"]]],
      ["Guild competition", [["Guild directory","guilds"],["Guild league","league"]]]
    ];
    return `<div class="shell arena-page">
      <div class="split-title">${title("Play and watch", "Arena", "Find an opponent, watch AI games, and follow team competition.")}<div class="action-row">${go("Find an opponent","lobby","button primary")}</div></div>
      <div class="arena-layout">
        <section aria-labelledby="archive"><div class="section-cap"><h2 id="archive">Featured replay</h2>${go("Match archive","ai-arena")}</div>
          <article class="archive-lead">${link(board(12,false,true),"watch","archive-board")}<div>${marker("Opening excerpt · D55")}<h3>${link("Model A vs Model B","watch")}</h3><p>Queen’s Gambit Declined · 9 moves</p>${go("Watch replay","watch")}</div></article>
        </section>
        <nav aria-label="Arena sections" class="arena-sections">${paths.map(([heading, pages]) =>
          `<section><div class="section-cap"><h2>${heading}</h2></div><div class="side-list">${pages.map(([label, page]) => go(label, page)).join("")}</div></section>`).join("")}</nav>
      </div>
    </div>`;
  }
  const isBoard = scene === "board" || scene === "board-post";
  const discussionSection = isBoard ? "board" : "community";
  const entries = isBoard ? boardTopics : topics;
  const detailParam = isBoard ? "post" : "topic";

  function detailHref(id) {
    return hrefFor(`${isBoard ? "board-post" : "discussion"}&${detailParam}=${id}`);
  }
  function topicRows() {
    const active = entries.filter(([type,name,description]) =>
      (state.topic === "All topics" || type === state.topic) &&
      (!state.search || [type,name,description].some(part => [part, tr(part)].some(text => text.toLowerCase().includes(state.search)))));
    if (!active.length) return `<div class="empty-state"><h2>${isBoard ? "No board posts" : "No matching discussions"}</h2><p>${isBoard ? "Try another category or search term." : "Try a different topic or search term."}</p></div>`;
    return active.map(([type, name, desc, id], index) => `<article class="topic-row">
      <a class="topic-entry" href="${detailHref(id)}" aria-labelledby="topic-${id}">
        <div class="topic-summary">${marker(type)}<h3 id="topic-${id}">${name}</h3><p>${desc}</p></div>
        ${index === 0 && type === "Game notes" ? `<div class="topic-thumb" aria-hidden="true">${board(12,false,true)}</div>` : ""}
        <span class="topic-arrow" aria-hidden="true">${arrow}</span>
      </a>
    </article>`).join("");
  }
  function community() {
    const label = isBoard ? "Search posts" : "Search discussions";
    const topics = ["All topics", ...new Set(entries.map(([name]) => name))];
    return `<div class="shell community-page">
      <div class="split-title">${isBoard
        ? title("Community", "Board", "Read notices, patch notes and general posts.")
        : title("Community / Forum", "The discussion board", "Study a position, ask a question, or share a game with the community.")}<div class="action-row"><button class="button primary" data-write="${isBoard ? "New board post" : "New discussion"}">${isBoard ? "New post" : "New discussion"} ${arrow}</button></div></div>
      <div class="club-grid"><section>
        <label class="topic-search">${icon("search",18)}<span class="sr-only">${label}</span><input id="topic-search" type="search" placeholder="${label}"></label>
        <div class="cohort-tabs" role="group" aria-label="${isBoard ? "Board categories" : "Filter discussions"}">${topics.map(name => `<button data-topic="${name}" type="button" aria-pressed="${state.topic === name}">${isBoard && name === "All topics" ? "All posts" : name}</button>`).join("")}</div>
        <div id="topics" aria-live="polite">${topicRows()}</div>
      </section><aside class="club-side">
        <div class="section-cap"><h2>${isBoard ? "Games and analysis" : "Study together"}</h2></div>
        <p>${isBoard ? "Discuss a position and share game analysis in the forum." : "Attach a PGN or link to a replay so readers can follow the position you’re discussing."}</p>
        <div class="side-list">${isBoard ? go("Forum","community") : go("Board","board")}${go("Find a game","search")}${go("Import a PGN","import")}${go("Fair play center","fair-play")}</div>
      </aside></div>
    </div>`;
  }
  function discussion() {
    const selected = query.get(detailParam);
    const entry = selected ? entries.find(([, , , id]) => id === selected) : entries[0];
    const back = isBoard ? "Back to board" : "Back to forum";
    if (!entry) {
      return `<div class="shell discussion-page">${title("Community", isBoard ? "This post is unavailable" : "This discussion is unavailable", isBoard ? "There is no example post at this address." : "There is no example discussion at this address.")}${go(back, discussionSection)}</div>`;
    }
    const [type, name, desc, id] = entry;
    const gameNote = id === "discussion" || id === "study-position";
    return `<div class="shell discussion-page">
      ${title((isBoard ? "Board / " : "Community / ") + type, name, desc)}
      <div class="thread-grid"><section>
        <article class="thread-post"><div class="section-cap"><h2>${isBoard ? "Post" : "Opening post"}</h2><span class="caption">Example member</span></div>
        <p>${gameNote ? "After 6…h6 I usually play 7.Bh4. White keeps the bishop pair, and the question shifts to how Black resolves the centre. What would make you prefer 7.Bxf6?" : desc}</p>
        ${gameNote ? `<div class="thread-position">${board(12,false,true)}${go("Open the position in replay","watch")}</div>` : isBoard ? "" : go("Read the benchmark evaluation protocol","method")}
        </article>
        ${isBoard ? "" : `<article class="thread-post"><div class="section-cap"><h2>Reply</h2><span class="caption">Example member</span></div><p>${gameNote ? "I would compare what happens on d5 before choosing. The replay keeps the last move visible while you step through the exchange." : "Linking the underlying record would make it easier for readers to check the claim."}</p></article>`}
        <button class="button primary" data-write="Reply">${isBoard ? "Write a reply" : "Write a reply"}</button>
      </section><aside class="club-side"><div class="side-list">${go(back,discussionSection)}${go("Opening explorer","openings")}${go("Report a thread","report")}</div></aside></div>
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
  function designTabs(label, panes) {
    return `<section class="view-tabs" data-view-tabs><div class="cohort-tabs" role="group" aria-label="${label}">
      ${panes.map(([name],index)=>`<button type="button" data-tab="${index}" aria-pressed="${index===0}">${name}</button>`).join("")}</div>
      ${panes.map(([,content],index)=>`<div class="tab-content" data-pane="${index}" ${index===0?"":"hidden"}>${content}</div>`).join("")}</section>`;
  }
  function insights() {
    const results = `<div class="section-cap"><h2>Results by colour</h2></div>
      ${[["White",3,1,2],["Black",2,2,2]].map(([label,w,d,l])=>`<div class="bar-entry"><strong>${label}</strong><div class="bar" role="img" aria-label="${w} wins, ${d} draws and ${l} losses"><i style="flex:${w}"></i><i style="flex:${d}"></i><i style="flex:${l}"></i></div><span>${w} W · ${d} D · ${l} L</span></div>`).join("")}`;
    const games = `<div class="section-cap"><h2>Recent game</h2></div><div class="list-row">${go("Queen’s Gambit Declined","review")}<span>Example opening · D55</span></div>`;
    const tabs = designTabs("Player analysis",[
      ["Overview", results+games],
      ["Openings", basicTable([["Opening","Colour","Games","Study"],["Queen’s Gambit Declined","White","3",go("Explorer","openings")],["Queen’s Gambit Declined","Black","2",go("Explorer","openings")]])],
      ["Time management", `<div class="empty-state"><h2>No clock times in this sample</h2><p>Import games containing clock annotations to see time spent by phase.</p>${go("Import a game","import")}</div>`],
      ["Game log",games],
      ["Habits",`<div class="list-row"><h3>Recurring positions</h3>${go("Inspect evidence","habits")}</div>`]
    ]);
    return `<div class="shell insights-page detail-page">
    <div class="split-title">${title("Study / Personal insights", "Your chess in detail", "Review a player’s game history and the positions behind their results.")}<div class="action-row">${go("Find a player","search","button outline")}</div></div>
    <div class="field-strip record-toolbar"><label>Window<select data-insight-window><option>All example games</option><option>Last 30 days</option><option>Last 90 days</option></select></label>${note("Sample PGN collection · Rapid")}</div>
    <div id="insights-data" class="analysis-layout"><section>${tabs}</section><aside class="club-side"><div class="section-cap"><h2>What to study</h2></div><p>Open a habit to see the positions and analysis behind it.</p><div class="side-list">${go("Recurring positions","habits")}${go("Opening explorer","openings")}${go("Saved games","profile")}</div></aside></div>
    <div id="insights-empty" class="empty-state" hidden><h2>No dated games in this sample</h2><p>Choose All example games to see the analysis layout.</p>${go("Open game import","import")}</div></div>`;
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
    const pg = `<form class="form-stack" id="pgn-form">
      <label>PGN<textarea name="pgn" rows="8" spellcheck="false" placeholder="${html('[Event "Example game"]')}"></textarea></label>
      <label>Choose a PGN file <input type="file" name="file" accept=".pgn,text/plain,application/x-chess-pgn"></label>
      <div class="action-row"><button class="button primary">Check PGN</button><button type="button" class="button outline" data-sample-pgn>Use example PGN</button></div>
      <p class="form-feedback" aria-live="polite"></p></form>`;
    const sources = `<div class="import-source"><div><h3>Chess.com</h3><p class="ui-hint">No account connected.</p></div><button class="button outline" data-preview="Connect Chess.com">Connect</button></div>
      <div class="import-source"><div><h3>Lichess</h3><p class="ui-hint">No account connected.</p></div><button class="button outline" data-preview="Connect Lichess">Connect</button></div>
      <div class="action-row">${go("Account connections","account&section=connections")}<button class="button outline" data-preview="Sync connected games">Preview sync</button></div>`;
    const position = `<form class="form-stack" data-preview-form="Position inputs are ready. Open the example board to inspect the design."><label>FEN<textarea rows="3" placeholder="Paste a position"></textarea></label><label>Position image<input type="file" accept="image/*"></label><div class="action-row"><button class="button primary">Preview position</button>${go("Open example","openings")}</div><p class="form-feedback" aria-live="polite"></p></form>`;
    return `<div class="shell form-page detail-page">${title("Study / Import", "Import a game", "Bring a PGN, position or connected game into the analysis desk.")}
      <div class="view-columns"><div>${designTabs("Import source",[["Paste or upload PGN",pg],["Connected accounts",sources],["FEN or position image",position]])}</div>
      <aside class="view-rail"><div class="section-cap"><h2>Example input</h2></div><p class="ui-hint">The sample contains a Queen’s Gambit Declined opening excerpt.</p>${go("View the replay","watch")}</aside></div></div>`;
  }
  function basicTable(rows) {
    return `<div class="bench-scroll" tabindex="0" role="region" aria-label="Example records"><table class="basic-table"><thead><tr>${rows[0].map(item => `<th scope="col">${item}</th>`).join("")}</tr></thead><tbody>${rows.slice(1).map(row => `<tr>${row.map((item,index) => index ? `<td>${item}</td>` : `<th scope="row">${item}</th>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  function method() {
    return `<div class="shell simple-page simple-article">${title("Benchmark / Protocol","Evaluation protocol","Compare models that played under the same conditions. A rating belongs to its cohort.")}
      <div class="article-layout"><nav aria-label="Protocol sections">${protocol.map(([name],i)=>`<a href="#section-${i}">${name}</a>`).join("")}</nav><article>
      ${protocol.map(([name,copy],i)=>`<section id="section-${i}"><h2>${name}</h2><p>${copy}</p></section>`).join("")}
      </article></div><div class="related-links">${go("Model standings","bench")}${go("Inspect a replay","watch")}${go("Submit a model","submit")}</div></div>`;
  }
  function index() {
    const links = (entries) => `<div class="index-list">${entries.map(([n,label,page])=>`<a href="${hrefFor(page)}"><span>${n}</span><strong>${label}</strong>${arrow}</a>`).join("")}</div>`;
    return `<div class="shell screen-index">${title("Design review","Screen index","Open the desktop and mobile Stitch counterparts in the local UI.")}
      <div class="section-cap"><h2>Desktop screens</h2>${note("35 views")}</div>${links(screens)}
      <div class="section-cap mobile-screen-index"><h2>Mobile counterparts</h2>${note("8 views · 390 px")}</div>${links(mobileScreens)}</div>`;
  }
  function updatePosition() {
    paint($("#position"), board(state.ply,state.flipped));
    const names = playerNames();
    const side = (white) => `${pixel(white ? "K" : "k")}<strong>${names[white ? 0 : 1]}</strong>${scene === "watch" ? `<span>${white ? "White" : "Black"}</span>` : ""}`;
    paint($("#top-player"), side(state.flipped));
    paint($("#bottom-player"), side(!state.flipped));
    $("[data-flip]").setAttribute("aria-pressed", String(state.flipped));
    const annotatedPly = Object.keys(moveNotes).map(Number).reverse().find(ply => ply <= state.ply);
    const annotatedMove = moves[annotatedPly - 1]?.[0];
    const turn = Math.ceil(annotatedPly / 2);
    const annotationTitle = annotatedMove
      ? "Position after " + turn + (annotatedPly % 2 ? ". " : "…") + annotatedMove
      : "Starting position";
    paint($("#position-note"), `${marker(annotationTitle)}<p>${moveNotes[annotatedPly]}</p>`);
    all("[data-ply]").forEach(button => {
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
    button.setAttribute("aria-label", tr(state.timer ? "Pause replay" : "Play replay"));
  }
  function matchMode(mode) {
    state.mode = mode;
    if (state.timer) playback();
    const live = mode === "live";
    all("[data-match-mode]").forEach(item => item.setAttribute("aria-pressed", String(item.dataset.matchMode === mode)));
    $("#match-status").textContent = tr(live ? "Waiting for a live game · Example state" : "Opening study · Sample PGN");
    all(".replay-controls button:not([data-flip]), [data-ply]").forEach(item => {item.disabled = live;});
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
      <div class="opening-filters"><label>Rating range<select id="opening-rating">${Object.keys(openingRows).map(group=>`<option value="${group}" ${group === state.openingRating ? "selected" : ""}>${group}</option>`).join("")}</select></label></div>
      <div id="opening-stats">${openingStats()}</div><p class="opening-caption">${note("Illustrative position sample · ½ point for a draw")}</p></div>`;
    const panels = {
      "Moves": moveTable(),
      "Telemetry": `<div class="panel-copy"><h2>Run telemetry</h2><p>Latency, input tokens and validation outcome attach to each recorded half-move.</p>${basicTable([["Field","Recorded"],["Elapsed","—"],["Tokens","—"],["Validation","—"]])}${note("This opening excerpt has no telemetry.")}</div>`,
      "Details": `<div class="panel-copy"><h2>Game record</h2><p>Queen’s Gambit Declined · ECO D55.<br>Opening excerpt through 9…Qxe7.</p><p>The example uses a legal position sequence and has no recorded result.</p>${pgnLink()}</div>`,
      "Engine": `<div class="panel-copy"><h2>Stockfish analysis</h2><p>Engine evaluation, depth and principal variation are attached to each half-move when available.</p>
        <label class="inline-field">Analysis state<select data-engine-preview><option value="Engine offline">Engine offline</option><option value="Analyzing position">Analyzing position</option><option value="Analysis failed">Analysis failed</option><option value="Insufficient data">Insufficient data</option></select></label>
        <p data-engine-status aria-live="polite">No engine is connected to this local UI.</p>${basicTable([["Engine","Evaluation","Depth"],["Stockfish","—","—"]])}</div>`,
      "Opening lines": opening,
      "Game actions": `<div class="panel-copy"><h2>Game actions</h2><p>Open a confirmation to preview actions during a player game.</p>
        <div class="action-row"><button class="button outline" data-preview="Offer draw">Offer draw</button><button class="button outline" data-preview="Resign match">Resign</button><button class="button outline" data-preview="Request rematch">Rematch</button></div>${go("Return to matchmaking","lobby")}</div>`,
      "Chat": `<div class="panel-copy"><h2>Match chat</h2><p>Player messages appear here during a game.</p><form class="form-stack" data-preview-form="Message preview ready. Nothing was sent."><label>Message<input type="text" required></label><button class="button outline">Preview message</button><p class="form-feedback" aria-live="polite"></p></form></div>`,
      "Match states": `<div class="panel-copy"><h2>Player match states</h2><p>Preview the board overlays used when play is interrupted or a game ends.</p><div class="action-row"><button class="button outline" data-preview="Opponent disconnected">Disconnected</button><button class="button outline" data-preview="Promote a pawn">Promotion</button><button class="button outline" data-preview="Match complete">Match complete</button></div></div>`
    };
    paint($("#replay-panel"), panels[state.watchTab]);
    if (state.mode === "live") all("[data-ply]").forEach(item => {item.disabled = true;});
    all("[data-replay-tab]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.replayTab === state.watchTab)));
  }
  function changePly(ply) {
    state.ply = Math.max(0, Math.min(moves.length, ply));
    updatePosition();
  }
  function writeDialog(kind) {
    const dialog = $("#dialog");
    paint(dialog, `<div class="dialog-head"><h2 id="dialog-title">${html(kind)}</h2><button class="icon-button" data-close aria-label="Close editor">${icon("close")}</button></div>
      <form id="draft-form" class="form-stack">
        ${kind === "New board post" ? '<label>Title<input type="text" required></label>' : kind === "New discussion" ? '<label>Topic<select><option>Game notes</option><option>AI matches</option><option>Opening study</option><option>Research &amp; data</option><option>Guild recruitment</option><option>Announcements</option></select></label><label>Title<input type="text" required></label>' : ""}
        ${scene === "community" || scene === "discussion" ? '<label>Post as<select><option>Guild profile</option><option>Anonymous</option></select></label>' : ""}
        <label>Message<textarea rows="6" required></textarea></label>
        <label>Game link <input type="url" placeholder="https://"></label>
        ${scene === "community" || scene === "discussion" ? '<label>PGN or position image <input type="file" accept=".pgn,image/*"></label>' : ""}
        <div class="action-row"><button class="button primary" type="submit">Preview draft</button></div>
        <p class="form-feedback" aria-live="polite"></p>
      </form>`);
    dialog.showModal();
  }
  const collections = collectionViews({
    title, marker, note, link, go, html, pixel, board, hrefFor,
    table: basicTable, query, boardStage, replayAside, boardFromFen
  });
  const views = {
    home, watch, bench, arena, review:watch, openings:watch, "player-game":watch,
    community, discussion, board:community, "board-post":discussion, study, insights, habits, import:importer, model:currentModel, compare:comparison, method, index
  };

  const render = collections[scene] || views[scene] || index;
  const preview = scene === "home" ? "" : `<div class="shell preview-notice">${marker("Design preview · Sample data")}</div>`;
  const markup = uiMarkup(`${preview}${pieceLibrary}<div id="main">${render()}</div>
    <footer class="site-footer" id="footer">${footerMarkup()}</footer>
    <dialog id="dialog" aria-labelledby="dialog-title"></dialog>`, locale);

  function connect(root) {
    container = root;
    const actionScope = new AbortController();
    const listener = (type, callback) => root.addEventListener(type, callback, { signal: actionScope.signal });
    if ($("#position")) {
      replayPanel();
      updatePosition();
      $(".board-stage").addEventListener("keydown", event => {
        if (state.mode === "live" || (event.key !== "ArrowRight" && event.key !== "ArrowLeft")) return;
        changePly(state.ply + (event.key === "ArrowRight" ? 1 : -1));
        event.preventDefault();
      }, { signal: actionScope.signal });
    }
    listener("click", event => {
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
        all("[data-cohort]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
        paint($("#standings"), benchmarkRows());
        paint($("#benchmark-metrics"), benchmarkMetrics());
      }
      if (data.sort) {
        state.sort = data.sort;
        paint($("#standings"), benchmarkRows());
        $(`[data-sort="${data.sort}"]`)?.focus();
      }
      if (data.topic) {
        state.topic = data.topic;
        all("[data-topic]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
        paint($("#topics"), topicRows());
      }
      if ("write" in data) writeDialog(data.write || "New discussion");
      if ("close" in data) $("#dialog").close();
      if ("samplePgn" in data) $("#pgn-form textarea").value = pgn;
    });
    listener("submit", async event => {
      const form = event.target;
      if (!["pgn-form","draft-form"].includes(form.id)) return;
      event.preventDefault();
      const feedback = $(".form-feedback",form);
      if (form.id === "pgn-form") {
        const file = form.elements.file.files[0];
        const text = (file ? await file.text() : form.elements.pgn.value).trim();
        paint(feedback, /\b1\s*\./.test(text)
          ? `Example input accepted. ${go("Open the bundled replay","review")}`
          : "Enter a PGN with move notation, or choose Use example PGN.");
        return;
      }
      feedback.textContent = tr("Draft preview is ready. Nothing has been posted.");
    });

    listener("input", event => {
      if (event.target.id !== "topic-search") return;
      state.search = event.target.value.trim().toLowerCase();
      paint($("#topics"), topicRows());
    });
    listener("change", event => {
      const input = event.target;
      if (input.matches("[data-bench-filter]")) {
        state[input.dataset.benchFilter] = input.value;
        paint($("#standings"), benchmarkRows());
        paint($("#benchmark-metrics"), benchmarkMetrics());
      }
      if (input.matches("[data-insight-window]")) {
        const filtered = input.selectedIndex !== 0;
        $("#insights-data").hidden = filtered;
        $("#insights-empty").hidden = !filtered;
      }
      if (input.matches("[data-engine-preview]")) {
        const messages = {
          "Engine offline":"No engine is connected to this local UI.",
          "Analyzing position":"Waiting for evaluation and principal variation · Preview state.",
          "Analysis failed":"Analysis did not finish · Preview state. Try choosing a shorter depth.",
          "Insufficient data":"Choose a recorded position with enough game data."
        };
        $("[data-engine-status]").textContent = tr(messages[input.value]);
      }
      if (event.target.id === "opening-rating") {
        state.openingRating = event.target.value;
        paint($("#opening-stats"), openingStats());
      }
      const form = event.target.closest(".comparison-form");
      if (!form) return;
      const {cohort, first, second, third} = form.elements;
      if (event.target === cohort) {
        for (const [index, select] of [first, second, third].entries()) {
          paint(select, comparisonOptions(cohort.value, cohortRows[cohort.value][index][0], index === 2));
        }
      }
      paint($("#compare-table"), comparisonData(first.value,second.value,third.value,cohort.value));
    });

    bindCollectionViews(root, actionScope.signal, html, tr, paint);
    return () => {
      actionScope.abort();
      clearInterval(state.timer);
    };
  }
  return { markup, connect };
}
