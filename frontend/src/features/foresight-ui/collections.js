export function collectionViews(ui) {
  const { title, marker, note, link, go, html, pixel, board, table, hrefFor, query, boardStage, replayAside, boardFromFen } = ui;
  const tabSet = (name, panels, selected = panels[0][0]) => `
    <section class="view-tabs" data-view-tabs>
      <div class="cohort-tabs" role="group" aria-label="${name}">${panels.map(([label], i) =>
        `<button type="button" data-tab="${i}" aria-pressed="${label === selected}">${label}</button>`).join("")}</div>
      ${panels.map(([label, content], i) => `<div class="tab-content" data-pane="${i}" ${label === selected ? "" : "hidden"}>${content}</div>`).join("")}
    </section>`;
  const select = (label, options, name = "") => `<label>${label}<select ${name ? `name="${name}"` : ""}>${options.map(option => `<option value="${html(option)}">${option}</option>`).join("")}</select></label>`;
  const field = (label, type = "text", attrs = "") => `<label>${label}${type === "textarea" ? `<textarea rows="5" ${attrs}></textarea>` : `<input type="${type}" ${attrs}>`}</label>`;
  const rim = (label, action = "") => `<div class="section-cap"><h2>${label}</h2>${action}</div>`;
  const action = (label, kind = "outline") => `<button type="button" class="button ${kind}" data-preview="${html(label)}">${label}</button>`;
  const hint = (text) => `<p class="ui-hint">${text}</p>`;
  const row = (label, desc, page) => `<div class="list-row link-row"><div><h3>${page ? link(label,page) : label}</h3><p>${desc}</p></div>${page ? go("Open",page) : ""}</div>`;
  const list = (entries) => `<div class="catalogue">${entries.map(args => row(...args)).join("")}</div>`;
  const side = (label, body) => `<aside class="view-rail">${rim(label)}${body}</aside>`;
  const split = (body, rail) => `<div class="view-columns"><div class="view-body">${body}</div>${rail}</div>`;
  const evidence = (items) => `<dl class="benchmark-evidence">${items.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>`;
  const intro = (label, name, desc, actions = "") => `<div class="split-title">${title(label,name,desc)}${actions ? `<div class="action-row">${actions}</div>` : ""}</div>`;
  const frame = (kind, contents) => `<div class="shell detail-page ${kind}">${contents}</div>`;
  const form = (fields, label, copy = "Preview ready. Changes are local to this screen.") => `<form class="form-stack design-form" data-preview-form="${html(copy)}">${fields}<div class="action-row"><button class="button primary">${label}</button></div><p class="form-feedback" role="status"></p></form>`;
  const cellLink = (text, page) => link(text,page,"text-link table-link");
  const sample = `<span class="sample-label">Illustrative record</span>`;

  const divisions = [
    ["Study Guild", "Game study and rapid team chess", "Division I", "Open", "r"],
    ["Endgame Circle", "Weekly endgame review", "Division I", "By application", "b"],
    ["Open File", "Opening preparation and blitz fixtures", "Division II", "Open", "n"]
  ];
  const fixtureTable = () => table([["Round","Home","Away","Status","Evidence"],
    ["Round 1","Study Guild","Endgame Circle","Archived",cellLink("Boards","guild-match")],
    ["Round 2","Open File","Study Guild","Schedule preview",cellLink("Fixture","guild-match")]]);
  const rankTable = () => table([["Rank","Player","Guild","Rating","30-day change","W–L–D"],
    ["01",cellLink("StudyPlayer","profile"),"Study Guild","1,840","+18","6–3–3"],
    ["02",cellLink("EndgamePlayer","profile"),"Endgame Circle","1,782","+12","5–4–3"],
    ["03",cellLink("FilePlayer","profile"),"Open File","1,701","+7","4–4–4"]]);
  function lobby() {
    const controls = [
      ["Bullet","1+0","1+0 · 2+1"],["Blitz","3+2","3+0 · 3+2 · 5+0"],
      ["Rapid","10+0","10+0 · 15+10"],["Classical","30+0","30+0 · 45+15"]
    ];
    const challenge = `
      <section class="matchmaker" data-matchmaker data-stage="idle">
        <fieldset class="time-picker"><legend>Choose a time control</legend>
          ${controls.map(([speed, notation, variants],index) => `<label><input type="radio" name="time" value="${notation}" ${index === 1 ? "checked" : ""}><span>${marker(speed)}<strong>${notation}</strong><small>${variants}</small></span></label>`).join("")}
        </fieldset>
        <div class="field-strip">${select("Game type",["Rated","Casual"])}${select("Rating range",["±150 Elo","±250 Elo","Any rating"])}${select("Colour",["Random","White","Black"])}</div>
        <div class="matchmaker-status" aria-live="polite">
          <div data-match-stage="idle"><p>Ready to search</p><button class="button primary" data-match-step="searching">Start search</button> ${action("Invite opponent")}</div>
          <div data-match-stage="searching" hidden><p>Searching for an opponent · Example state</p><button class="button outline" data-match-step="canceled">Cancel search</button> <button class="button outline" data-match-step="found">Preview match found</button></div>
          <div data-match-stage="found" hidden><p>Opponent found · Example match</p>${go("Open the board","player-game","button primary")} <button class="button outline" data-match-step="idle">Back to setup</button></div>
          <div data-match-stage="canceled" hidden><p>Matchmaking canceled</p><button class="button primary" data-match-step="idle">Choose another time control</button></div>
        </div>
      </section>`;
    return frame("lobby-page",`${intro("Arena / Matchmaking","Find a game","Choose a time control, rating range and opponent preference.")}${split(challenge,side("Your ratings",evidence([["Blitz","—"],["Rapid","—"]])+rim("Active lobby")+hint("No live lobby data in this preview.")+go("Player rankings","rankings")))}`);
  }
  function rankings() {
    return frame("player-rankings",`${intro("Arena / Players","Player rankings","Browse player results and guild affiliations within a time control.",go("Find a game","lobby","button primary"))}
    <div class="field-strip record-toolbar">${select("Time control",["Rapid","Blitz","Bullet","Classical"],"control")}${select("Season",["Example season","Earlier seasons"],"season")}${sample}</div>${rankTable()}
    <div class="related-links">${go("Guild standings","league")}${go("Find a player","search")}</div>`);
  }
  function guildDirectory() {
    return frame("guild-directory",`${intro("Arena / Guilds","Find your guild","Find a guild for match preparation, team fixtures or weekly game study.",action("Create a guild","primary"))}
    <div class="field-strip record-toolbar" data-guild-filter>${select("Division",["All divisions","Division I","Division II"],"division")}${select("Recruitment",["Any status","Open","By application"],"recruitment")}</div>
    <div class="guild-ledger">${divisions.map(([name, desc, division, recruitment, piece]) => `<article data-guild data-division="${division}" data-recruitment="${recruitment}" class="guild-row">
      <div class="guild-emblem">${pixel(piece)}</div>
      <div>${marker(division)}<h2>${go(name,"guild")}</h2><p>${desc}</p></div><span class="record-state">${recruitment}</span></article>`).join("")}</div>`);
  }
  function guild() {
    const roster = table([["Player","Role","Rapid"],[cellLink("StudyPlayer","profile"),"Captain","1,840"],["FilePlayer","Board 2","1,701"],["OpenFile","Reserve","—"]]);
    const panels = [
      ["Overview",`${rim("Upcoming and recent fixtures")}${fixtureTable()}${rim("Core roster")}${roster}`],
      ["Members",`${rim("Guild roster",action("Approve applications"))}${roster}`],
      ["Matches",fixtureTable()],
      ["Discussions",list([["Study QGD together","Share a PGN and agree on a review position.","discussion"],["Guild notice board","Find the next meeting and fixtures.","community"]])],
      ["Achievements",list([["Opening study contributor","Shared an annotated example PGN."],["Team fixture participant","Completed an example league round."]])]
    ];
    return frame("guild-profile",`
      <div class="profile-mast"><div class="guild-emblem large">${pixel("r")}</div>${title("Guilds / Division I","Study Guild","Opening preparation and rapid team chess.")}<div class="action-row">${action("Apply to join","primary")}${action("Manage guild")}</div></div>
      ${split(tabSet("Guild profile",panels),side("Guild desk",hint("Recruitment is open in this example.")+go("Recruitment settings","account")+go("Guild league","league")+go("Guild discussion","community")))}`);
  }
  function league() {
    const playoffs = `<div class="bracket"><div>${marker("Semifinals")}<p>Study Guild <strong>vs</strong> Open File</p><p>Endgame Circle <strong>vs</strong> Centre File</p></div><div>${marker("Final")}<p>Winner A <strong>vs</strong> Winner B</p></div></div>`;
    return frame("league-page",`${intro("Team competition","Guild league","Read division standings, pairings and the route through playoffs.",go("Guild directory","guilds","button outline"))}
    <div class="field-strip record-toolbar">${select("Season",["Example season","Season archive"])}${select("Division",["Division I","Division II"])}</div>
    ${split(tabSet("League sections",[
      ["Standings",`${table([["Pos","Guild","W–D–L","Points"],["01",cellLink("Study Guild","guild"),"3–1–0","10"],["02","Endgame Circle","2–1–1","7"],["03","Open File","1–2–1","5"]])}${rim("Fixtures")}${fixtureTable()}`],
      ["Fixtures",fixtureTable()],["Playoffs",playoffs],["Past champions",list([["Example season archive","Completed seasons appear here after results are published."]])]
    ]),side("Playoff bracket",playoffs+hint("Seedings and results are illustrative.")))}`);
  }
  function guildMatch() {
    return frame("guild-match-page",`${intro("Guild league / Round 1","Team match detail","Review the aggregate score and each board in the lineup.",go("League standings","league","button outline"))}
    <div class="scoreline"><div>${pixel("r")}<strong>Study Guild</strong></div><b>1½ <span>:</span> ½</b><div>${pixel("b")}<strong>Endgame Circle</strong></div></div>
    ${tabSet("Team match detail",[
      ["Boards",table([["Board","Study Guild","Score","Endgame Circle","Record"],["1","StudyPlayer","1–0","EndgamePlayer",cellLink("Replay","watch")],["2","FilePlayer","½–½","OpenFile",cellLink("Replay","watch")]])],
      ["Lineup",table([["Board","Home","Away","Time control"],["1","StudyPlayer","EndgamePlayer","Rapid 10+5"],["2","FilePlayer","OpenFile","Rapid 10+5"]])],
      ["Discussion",list([["Round 1 review","Open the group discussion and share a position.","community"]])]
    ])}`);
  }
  function aiArena() {
    return frame("ai-arena-page",`${intro("AI arena / Championship","AI match archive","Watch opening studies and inspect model pairings under a fixed evaluation protocol.",go("Model standings","bench","button primary"))}
    ${split(`<section class="ai-lead">${link(board(12,false,true),"watch","archive-board")}<div>${marker("Featured replay · D55")}<h2>Model A vs Model B</h2><p>Follow the Queen’s Gambit Declined through the central exchange.</p>${go("Open replay","watch","button primary")}</div></section>
      ${tabSet("AI events",[["Recent matches",list([["Model A vs Model B","Rapid 10+5 · Opening excerpt","watch"],["Opening set A","Run configuration and sample records","workspace"]])],["Upcoming rounds",list([["Round 2 · Schedule preview","No live start time in the design preview.","tournaments"]])]])}`,
      side("Competition desk",evidence([["Format","Standard chess"],["Opening set","Mirrored"],["Cohort","Rapid 10+5"]])+
        list([["Tournament archive","Fixtures and downloadable records","tournaments"],["Evaluation protocol","Pairings, exclusions and rating","method"],["Submit a model","See entry requirements","submit"]])))}`);
  }
  function tournaments() {
    const events = table([["Status","League","Matchup","Scheduled","Record"],
      ["Archived","AI Arena","Model A vs Model B","Example round 1",cellLink("Replay","watch")],
      ["Schedule preview","Guild League","Open File vs Study Guild","Example round 2",cellLink("Lineup","guild-match")]]);
    return frame("schedule-page",`${intro("Arena / Schedule","Tournaments","Browse rounds in a list or calendar and open archived games.")}
      <div class="field-strip record-toolbar">${select("League",["All leagues","AI Arena","Guild League"])}${select("Season",["Example season","Archive"])}${sample}</div>
      ${tabSet("Schedule layout",[["List view",events],["Calendar",`<div class="schedule-calendar">${["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map((day,index)=>`<div>${marker(day)}${index===2?go("Round 1","watch"):index===5?go("Round 2","guild-match"):"<span>—</span>"}</div>`).join("")}</div>`],["Archived",list([["AI opening set · Round 1","Archived example game and replay","watch"],["Guild round 1","Team boards and aggregate score","guild-match"]])]])}`);
  }
  function submit() {
    const fields = `${select("Division",["Zero-tool chess · Standard","Research-only evaluation"])}${field("Provider","text","required")}${field("Model version","text","required")}${field("Adapter documentation URL","url","required")}${field("Configuration and limits","textarea","required")}`;
    return frame("submit-page",`${intro("Benchmark / Submissions","Submit a model","Describe a reproducible model configuration for review.",go("Evaluation protocol","method","button outline"))}
    ${split(`<section>${rim("Submission details")}${form(fields,"Preview verification","Submission preview ready. No model has been submitted.")}</section>`,
      side("Verification checklist",`<ol class="checklist"><li>Provide a versioned model identifier.</li><li>Declare tools, time limits and response format.</li><li>Link the adapter documentation.</li><li>Include a way to reproduce the setup.</li></ol>`+go("Read the protocol","method")))}`);
  }
  function records() {
    const platform = query.get("platform") === "lichess" ? "lichess" : "chess.com";
    const username = (query.get("username") ?? "").trim();
    const examples = [["chess.com","Chess.com","StudyPlayer"],["lichess","Lichess","EndgamePlayer"]];
    const resultLink = (platform, name) => `records&platform=${platform}&username=${name}`;
    const example = examples.find(([key,,name]) => key === platform && name.toLowerCase() === username.toLowerCase());
    const lookup = `<form action="${hrefFor("records")}" class="search-form record-toolbar">
      <div class="field-strip records-fields">
        <label>Platform<select name="platform">${examples.map(([key,label]) => `<option value="${key}"${key === platform ? " selected" : ""}>${label}</option>`).join("")}</select></label>
        <label class="records-name">Username<input type="search" name="username" value="${html(username)}" placeholder="Chess account name" required></label>
        <button type="submit" class="button primary">Search records</button>
      </div>
    </form>`;
    const results = example
      ? `${rim("Example records")}${list([[example[2], example[1] + " · Sample account", "insights"]])}`
      : `${username ? hint("No example records for this account. Open a sample account below.") : ""}
        ${rim("Sample accounts")}${list(examples.map(([key,label,name])=>[name,label,resultLink(key,name)]))}`;
    return frame("search-page records-page",`${intro("Player records", "Player records", "Look up a Chess.com or Lichess username. This preview uses sample accounts.")}
      ${split(lookup + results, side("Analysis tools",list([["Game review","Open a game and step through its moves.","review"],["Analysis desk","Explore results, openings and playing habits.","study"],["Game and player search","Find games, players and openings.","search"]])))}`);
  }
  function search() {
    const term = html(query.get("q") ?? "");
    const searchForm = `<form class="search-form record-toolbar" data-library-search>${field("Game, player, opening or FEN","search",`name="game" value="${term}" placeholder="Queen’s Gambit Declined"`)}
      <div class="field-strip">${select("Source",["All sources","Foresight","Chess.com","Lichess"])}${select("Time control",["Any time control","Rapid","Blitz"])}${select("Result",["Any result","White wins","Draw","Black wins"])}<button class="button primary">Search examples</button></div></form>`;
    const results = `<div class="search-results" aria-live="polite"><article class="archive-lead" data-result="queen gambit declined d55 model a model b foresight e4 d4">
      ${link(board(12,false,true),"watch","archive-board")}<div>${marker("Example game · D55")}<h2>${link("Queen’s Gambit Declined","review")}</h2><p>Model A vs Model B · Opening excerpt</p>${go("Review game","review")}</div></article>
      ${["StudyPlayer","EndgamePlayer"].map(name=>`<div class="list-row" data-result="${name.toLowerCase()} player rapid"><strong>${name}</strong>${go("View player","profile")}</div>`).join("")}<p data-search-empty hidden>No matching example records.</p></div>`;
    return frame("search-page",`${intro("Library / Search","Find a game or player","Search a game record, opening or player and open it for study.",go("Upload PGN","import","button outline"))}
      ${split(searchForm+results,side("Game sources",hint("Connect an account or import a local PGN to build a library.")+go("Connected accounts","account&section=connections")+go("Import game","import")))}`);
  }
  function puzzles() {
    return frame("puzzles-page",`${intro("Study / Puzzles","Train a position","Practise a position from a game, then revisit your decisions.",go("Training history","progress","button outline"))}
      ${split(`<article class="puzzle-feature">${link(board(4,false,true),"puzzle","archive-board")}<div>${marker("Daily puzzle · Opening play")}<h2>Develop with a threat</h2><p>White to move after 2…e6. Develop a piece while increasing the pressure on d5.</p>${go("Solve position","puzzle","button primary")}</div></article>
        ${rim("Practise by theme")}${list([["Opening pressure","Development and central tension.","puzzle"],["Recurring positions","Open an example from habit analysis.","habits"],["Game review","Turn a position from a replay into a study.","review"]])}`,
        side("Training desk",hint("Solve, review, and replay a sample position.")+go("Puzzle progress","progress")+go("Personal insights","insights")))}`);
  }
  function puzzle() {
    return frame("match-page puzzle-page",`${intro("Puzzles / Development","Develop with a threat","White to move after 2…e6 in the Queen’s Gambit Declined.",go("Puzzle hub","puzzles","button outline"))}
      <div class="match-grid">${boardStage()}<aside class="replay-aside puzzle-aside">
      ${rim("Choose a continuation")}<p>Which move develops a piece and adds support to White’s central play?</p>
      <div class="puzzle-options" data-puzzle><button class="button outline" data-answer="correct">3.Nc3</button><button class="button outline" data-answer="try">3.h3</button><button class="button outline" data-answer="try">3.a3</button>
      <p class="form-feedback" aria-live="polite" data-puzzle-feedback></p><details><summary>Show hint</summary><p>Look at the knight on b1 and its path toward the centre.</p></details>
      <div class="action-row"><button class="button outline" data-puzzle-reset>Retry</button>${go("Next practice theme","puzzles")}</div></div></aside></div>
      <div hidden>${replayAside(["Moves"])}</div>`);
  }
  function progress() {
    return frame("puzzle-progress",`${intro("Puzzles / Progress","Training history","Review recent positions and decide what to practise next.",go("Solve a puzzle","puzzle","button primary"))}
      ${evidence([["Collection","Example sessions"],["Puzzles reviewed","4"],["Themes","Development · Endgames"]])}
      ${split(`${rim("Recent attempts")}${table([["Position","Theme","Outcome","Review"],["Develop with a threat","Centre","Solved",cellLink("Retry","puzzle")],["Defend the centre","Opening","To revisit",cellLink("Practice","puzzle")],["Rook activity","Endgame","To revisit",cellLink("Study","workspace")]])}`,
      side("Theme work",`<div class="practice-meter"><span>Development</span><progress value="2" max="3">2 of 3</progress></div><div class="practice-meter"><span>Endgame technique</span><progress value="1" max="3">1 of 3</progress></div>`+go("Habit analysis","habits")))}`);
  }
  function lab() {
    const library = [
      ["Opening studies", [["The bishop on g5","Annotated Queen’s Gambit position.","discussion"]]],
      ["Game analysis", [["Rook endings notebook","Three chapters with board and commentary.","workspace"]]],
      ["AI experiments", [["Opening set A","Review examples and trace evidence to a replay.","workspace"]]],
      ["Model benchmarking", [["Evaluation protocol","Inspect reproducibility and exclusions.","method"]]]
    ];
    return frame("lab-page",`${intro("Research / Reading room","Research lab","Read annotated work, inspect experiments and start a study.",go("Open workspace","workspace","button primary"))}
    <section class="research-lead"><div>${marker("Featured study · Endgame")}<h2>Rook endings notebook</h2><p>Study Lucena, Philidor, and the Vancura position alongside a board and editable notes.</p>${go("Read the study","workspace")}</div><div class="research-mark">${pixel("r")}</div></section>
    ${tabSet("Research collections",[["All studies",list(library.flatMap(([,entries])=>entries))],...library.map(([name,entries])=>[name,list(entries)])])}`);
  }
  function workspace() {
    const book = [
      ["Lucena bridge","Use the fourth rank as shelter for the king while the pawn approaches promotion.","1K6/1P1k4/8/8/8/7r/8/4R3"],
      ["Philidor defence","Keep the opposing king out with the third-rank defence.","4k3/8/r7/4PK2/8/8/8/4R3"],
      ["Vancura draw","Check from the side when the rook pawn is far advanced.","R7/6k1/P7/1r6/8/8/6K1/8"]
    ];
    return frame("workspace-page",`${intro("Research / Study editor","Rook endings notebook","Arrange chapters and annotate study positions.",action("Save draft")+action("Publish study","primary"))}
      <div class="workspace-grid">
        <aside class="chapter-nav">${rim("Chapters",action("Add chapter"))}${book.map(([name],i)=>`<button data-chapter="${i}" aria-pressed="${i===0}">${String(i+1).padStart(2,"0")} <span>${name}</span></button>`).join("")}</aside>
        <section class="workspace-board" aria-label="Study position">${book.map(([name,,fen],i)=>`<div data-chapter-board="${i}" ${i===0?"":"hidden"}>${boardFromFen(fen,name)}${note(name+" · Study position")}</div>`).join("")}${go("Import position","import")}</section>
        <div>${book.map(([name,desc],i)=>`<section data-chapter-panel="${i}" ${i===0?"":"hidden"}>${rim(name)}<p>${desc}</p>${form(field("Study notes","textarea"),"Preview note","Note preview updated.")}</section>`).join("")}</div>
      </div>`);
  }
  function profile() {
    const history = table([["Game","Time control","Result","Review"],
      ["Queen’s Gambit Declined","Rapid","Opening excerpt",cellLink("Open","review")],
      ["Centre study","Rapid","Illustrative record",cellLink("Study","habits")]]);
    return frame("account-profile",`
      <div class="profile-mast"><div class="guild-emblem large">${pixel("n")}</div>${title("Account / Member profile","StudyPlayer","Study Guild · Example member")}${go("Account settings","account","button outline")}</div>
      ${evidence([["Rapid","1,840"],["Blitz","—"],["Puzzle rating","—"]])}
      ${tabSet("Profile sections",[
        ["Achievements",`<div class="achievement-ledger">${[["r","Guild fixture","Team competition"],["b","Opening study","Game analysis"],["n","Puzzle set","Practice"]].map(([piece,name,type])=>`<div>${pixel(piece)}<strong>${name}</strong>${note(type)}</div>`).join("")}</div>${rim("Recent games")}${history}`],
        ["Games",history],
        ["Identity",form(field("Display name","text",'value="StudyPlayer" required')+select("Guild title",["Member","Opening study contributor"])+field("Avatar image","file",'accept="image/*"'),"Preview profile")],
        ["Community",list([["Where should the c1 bishop go?","Example member discussion.","discussion"]])]
      ])}`);
  }
  function account() {
    const selected = { "sign-in":"Sign in", register:"Create account", connections:"Connections", appearance:"Appearance", verify:"Verify email", privacy:"Privacy" }[query.get("section")] ?? "Sign in";
    const login = form(field("Email","email","required")+field("Password","password","required"),"Preview sign-in","This is the sign-in design. No session was started.");
    const register = form(field("Email","email","required")+field("Display name","text","required")+field("Password","password","required")+ '<label class="check-field"><input type="checkbox" required> I accept the community rules and privacy terms</label>',"Preview account");
    const connect = list([["Chess.com","Connect game history"],["Lichess","Connect game history"]])+`<div class="action-row">${action("Connect Chess.com")}${action("Connect Lichess")}</div>`;
    const appearance = `<fieldset class="appearance-choice"><legend>Color theme</legend><button type="button" class="button outline" data-appearance="light">Warm ivory</button> <button type="button" class="button outline" data-appearance="dark">Warm charcoal</button></fieldset><div class="appearance-choice"><h3>Language</h3><div class="action-row"><button type="button" class="button outline" data-locale="en">English</button><button type="button" class="button outline" data-locale="ko">Korean</button></div></div>`;
    return frame("account-page",`${intro("Account","Your account","Preview authentication, connections and reading preferences.",go("Your profile","profile","button outline"))}
      ${split(tabSet("Account settings",[["Sign in",login],["Create account",register],["Connections",connect],["Appearance",appearance],
        ["Verify email",form(field("Verification code","text",'required inputmode="numeric"'),"Preview verification")],
        ["Privacy",`${form(select("Profile visibility",["Members","Private","Public"]),"Preview privacy")}${action("Account deletion review")}`]],selected),
      side("Your account",hint("Example forms document the account flow. Inputs stay in this tab.")+go("Fair play center","fair-play")+go("Profile","profile")))}`);
  }
  function admin() {
    const batch = table([["Run","Matchup","Status","Cost","Controls"],
      ["Example run 01","Model A vs Model B","Archived","—",cellLink("Inspect","workspace")],
      ["Example run 02","Model C vs Model D","Queued preview","—",cellLink("Inspect","workspace")]]);
    return frame("admin-page",`${intro("Administration","Operations desk","Inspect evaluation batches, moderation and publication states.",action("Schedule batch","primary"))}
      ${evidence([["Run queue","Example data"],["Community cases","Review queue"],["Announcements","Draft"]])}
      ${tabSet("Operations",[["Evaluation runs",batch],["Moderation",list([["Fair play review","Open an example case and inspect evidence.","fair-admin"],["Community moderation","Review discussion context.","community"]])],
        ["Announcement",form(field("Title","text","required")+field("Announcement","textarea","required"),"Preview global announcement","Announcement preview ready. Nothing has been published.")],
        ["Audit log",table([["Action","Scope","Status"],["Review opened","Example case","Recorded example"],["Batch previewed","Sample cohort","Draft"]])]])}`);
  }
  function fairPlay() {
    return frame("fair-play-page",`${intro("Community / Policies","Fair play center","Understand what is allowed in play, how to report a concern, and how review works.",go("Report a concern","report","button primary"))}
      ${split(`<article class="rules-article"><section>${rim("During a game")}<p>Play your own moves. Use engines, external advice and analysis tools only in sections explicitly designated for study.</p></section>
      <section>${rim("What to include")}<p>Link the game or discussion, identify the relevant move or excerpt, and describe what you observed.</p></section>
      <section>${rim("Review and appeal")}<p>Evidence and decisions are shown separately. Use the appeal form to add context to a decision.</p>${action("Open appeal form")}</section></article>`,
      side("Case workflow",list([["Submit evidence","Add a record and relevant position.","report"],["Read a game record","Find an example PGN or discussion.","search"]])+action("Preview case history")))}`);
  }
  function report() {
    return frame("report-page",`${intro("Fair play / Report","Report a concern","Provide enough context for a reviewer to find the record and the position.")}
      ${split(form(select("Concern",["External engine assistance","Discussion conduct","Other issue"])+field("Game or discussion link","url","required")+field("Move and evidence","textarea","required"),"Preview report","Report preview ready. No report was sent."),
      side("Helpful evidence",hint("Use a record link, move number, and a brief description.")+go("Find a game","search")+go("Fair play policy","fair-play")))}`);
  }
  function fairAdmin() {
    const decisions = `<div class="action-row review-actions">${action("Clear and dismiss")}${action("Escalate to senior reviewer")}${action("Confirm violation and rating refund")}</div>`;
    return frame("fair-admin-page",`${intro("Administration / Fair play","Fair play review","Review the report, example match evidence and decision controls.",go("Operations desk","admin","button outline"))}
      ${split(`<section>${rim("Case queue")}${table([["Case","Concern","Status"],["Example 01","Game assistance","In review"],["Example 02","Discussion conduct","New"]])}
      ${tabSet("Case evidence",[
        ["Evidence",`<div class="case-evidence">${board(12,false,true)}<div>${marker("Example 01 · Game evidence")}<h3>Queen’s Gambit Declined</h3><p>Inspect the linked record before evaluating the report.</p>${go("Review match","watch")}</div></div>`],
        ["History",list([["Report received","Example case entry."],["Review opened","Decision pending."]])],
        ["Decision",`<p>Record a reason and choose a review outcome.</p>${field("Decision notes","textarea")}${decisions}`]
      ])}</section>`,side("Case summary",evidence([["Status","In review"],["Source","Example PGN"]])+hint("Example state. These controls open a local preview.")))}
      ${decisions}`);
  }

  return { lobby, rankings, guilds:guildDirectory, guild, league, "guild-match":guildMatch, "ai-arena":aiArena,
    tournaments, submit, records, search, puzzles, puzzle, progress, lab, workspace, profile, account, admin, "fair-play":fairPlay, report, "fair-admin":fairAdmin };
}

export function bindCollectionViews(root, signal, escape, tr, paint) {
  const select = (selector, scope = root) => scope.querySelector(selector);
  const all = (selector, scope = root) => scope.querySelectorAll(selector);
  function librarySearch(form) {
    const term = form.elements.game.value.trim().toLowerCase();
    const results = all("[data-result]");
    let count = 0;
    for (const result of results) {
      result.hidden = !!term && !result.dataset.result.includes(term) && !result.textContent.toLowerCase().includes(term);
      if (!result.hidden) count++;
    }
    select("[data-search-empty]").hidden = count > 0;
  }
  root.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const state = button.dataset;
    if (state.tab) {
      const group = button.closest("[data-view-tabs]");
      for (const item of all("[data-tab]",group)) item.setAttribute("aria-pressed", String(item === button));
      for (const pane of all("[data-pane]",group)) pane.hidden = pane.dataset.pane !== state.tab;
    }
    if (state.matchStep) {
      const setup = button.closest("[data-matchmaker]");
      setup.dataset.stage = state.matchStep;
      for (const panel of all("[data-match-stage]",setup)) panel.hidden = panel.dataset.matchStage !== state.matchStep;
      select("[data-match-stage]:not([hidden]) :is(button,a)",setup)?.focus();
    }
    if (state.chapter) {
      for (const chapter of all("[data-chapter]")) chapter.setAttribute("aria-pressed",String(chapter === button));
      for (const panel of all("[data-chapter-panel]")) panel.hidden = panel.dataset.chapterPanel !== state.chapter;
      for (const board of all("[data-chapter-board]")) board.hidden = board.dataset.chapterBoard !== state.chapter;
    }
    if (state.answer) {
      select("[data-puzzle-feedback]").textContent = tr(state.answer === "correct"
        ? "Correct. Nc3 develops and challenges d5." : "Try again. Look for a move that develops toward the centre.");
      for (const option of all("[data-answer]")) option.setAttribute("aria-pressed", String(option === button));
    }
    if ("puzzleReset" in state) {
      select("[data-puzzle-feedback]").textContent = "";
      for (const option of all("[data-answer]")) option.setAttribute("aria-pressed", "false");
    }
    if (state.preview) {
      const dialog = select("#dialog");
      const previews = {
        "Notifications": "<p>You’re up to date. Match invites and community replies will appear here.</p>",
        "Opponent disconnected": "<p>Waiting for the opponent to reconnect. Match controls and the board remain visible.</p>",
        "Match complete": "<p>Example result · ½–½. Open the replay to continue studying the final position.</p>",
        "Promote a pawn": '<p>Choose a promotion piece in an active game.</p><div class="promotion-picker"><button class="button outline" data-close>Queen</button><button class="button outline" data-close>Rook</button><button class="button outline" data-close>Bishop</button><button class="button outline" data-close>Knight</button></div>',
        "Offer draw": "<p>Your opponent would receive a draw offer. Continue or return to the board.</p>",
        "Resign match": "<p>Resigning ends an active game and awards the point to your opponent.</p>",
        "Request rematch": "<p>Send a new challenge using the same time control.</p>"
      };
      const preview = previews[state.preview] ?? "<p>This is a design preview. No request has been submitted.</p>";
      paint(dialog, `<div class="dialog-head"><h2 id="dialog-title">${escape(state.preview)}</h2><button type="button" class="icon-button" data-close aria-label="Close dialog">×</button></div>${preview}<div class="action-row"><button type="button" class="button outline" data-close>Done</button></div>`);
      dialog.showModal();
    }
  }, {signal});
  root.addEventListener("change", event => {
    const filter = event.target.closest("[data-guild-filter]");
    if (!filter) return;
    const division = select("[name=division]",filter).value;
    const recruitment = select("[name=recruitment]",filter).value;
    for (const guild of all("[data-guild]")) {
      guild.hidden = (division !== "All divisions" && division !== guild.dataset.division) ||
        (recruitment !== "Any status" && recruitment !== guild.dataset.recruitment);
    }
  },{signal});
  root.addEventListener("submit", event => {
    const form = event.target;
    if (form.matches("[data-library-search]")) {
      event.preventDefault();
      librarySearch(form);
    }
    if (form.matches("[data-preview-form]")) {
      event.preventDefault();
      select(".form-feedback",form).textContent = tr(form.dataset.previewForm);
    }
  }, {signal});
  const search = select("[data-library-search]");
  if (search?.elements.game.value.trim()) librarySearch(search);
}
