import { Chess, type Move } from "chess.js";
import type { ReportDrill } from "@/features/user-profile/types";
import { drillId } from "@/features/user-profile/drillId";
import { missed, type Drills } from "./history";
import { roundDuration, type Progress, type TimedRun } from "../practiceState";
import { lessons } from "../lessons/course";
import { moveLabel, readLine, text, trap, type Copy } from "../practice";
import lichess from "./lichess.json";

export const topics = {
  opening: text("오프닝", "Opening"), middlegame: text("미들게임", "Middlegame"), endgame: text("엔드게임", "Endgame"),
  fork: text("포크", "Fork"), pin: text("핀", "Pin"), attraction: text("유인", "Attraction"),
  mateIn1: text("1수 메이트", "Mate in one"), mateIn2: text("2수 메이트", "Mate in two"), backRankMate: text("백랭크", "Back rank"),
};
export type Topic = keyof typeof topics;
export const levels = [text("전체", "All"), text("초급", "Beginner"), text("중급", "Intermediate"), text("고급", "Advanced")];
export const labels = {
  daily: text("데일리 퍼즐", "Daily puzzle"), free: text("자유 퍼즐", "Free play"), timed: text("타임어택", "Time attack"),
  mine: text("내 경기", "My games"), review: text("오답 복습", "Review mistakes"), history: text("풀이 기록", "Puzzle history"),
  custom: text("퍼즐 만들기", "Create a puzzle"), lesson: text("직접 풀기", "Lesson practice"),
};
export type Mode = keyof typeof labels;
export type Puzzle = {
  id: string;
  line: Move[];
  lead: Move[];
  title: Copy;
  note: Copy;
  goal: Copy;
  phase: Copy;
  topic: Copy;
  rating?: number;
  lesson?: number;
  assignment?: number;
};

export const legalMate: Puzzle = {
  id: "legal", line: trap.slice(10), lead: trap.slice(8, 10), rating: 1465, lesson: 3,
  title: text("퀸을 내준 이유", "Offering the queen"),
  note: text("흑 비숍이 d1에서 백의 퀸을 잡았습니다.", "Black’s bishop took the white queen on d1."),
  goal: text("두 수 안에 체크메이트해 보세요!", "Deliver checkmate in two moves!"),
  phase: topics.opening, topic: topics.attraction,
};

// CC0 Lichess puzzle database, December 2026. Selected for popularity, rating confidence
// and coverage across all nine themes and three bands. The first ply sets up the exercise.
const library = new Map(lichess.map(seed => [seed.id, seed]));
export const catalog = [{ id: legalMate.id, rating: legalMate.rating!, themes: ["opening", "attraction", "mateIn2"] }, ...lichess];
const findMove = text("가장 좋은 수를 찾아보세요.", "Find the best continuation.");
const position = text("주어진 국면", "Starting position");
const variation = text("추천 수순", "Best line");
const lessonFor: Partial<Record<Topic, number>> = { fork: 2, pin: 3, backRankMate: 4, attraction: 6 };

function fromSeed(seed: typeof lichess[number]): Puzzle {
  const game = new Chess(seed.fen);
  const [setup, ...line] = seed.moves.split(" ").map(code => game.move(code));
  const [phase, ...themes] = seed.themes as Topic[];
  const topic = themes.includes("backRankMate") ? "backRankMate" : themes[0];
  const last = moveLabel(setup);
  const goal = themes.includes("mateIn1") ? text("한 수로 체크메이트하세요.", "Deliver mate in one.")
    : themes.includes("mateIn2") ? text("두 수 안에 체크메이트하세요.", "Deliver mate in two.") : findMove;
  return {
    id: seed.id, line, lead: [setup], rating: seed.rating, phase: topics[phase], topic: topics[topic] ?? variation,
    title: topics[topic] ?? topics[phase], note: text(`상대의 마지막 수: ${last}`, `Your opponent played ${last}.`), goal,
    lesson: lessonFor[topic],
  };
}

export function daily(date: Date) {
  // The course's opening example starts the daily rotation at launch, changing at local midnight.
  const day = (Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) - Date.UTC(2026, 11, 19)) / 86400000;
  const index = ((day % catalog.length) + catalog.length) % catalog.length;
  return index === 0 ? legalMate : fromSeed(lichess[index - 1]);
}

export function fromInput(fen: string, solution: string, before?: string | null, last?: string | null): Puzzle | null {
  const line = readLine(fen.trim(), solution);
  if (!line) return null;
  const id = `custom:${new Chess(line[0].before).hash()}:${line.map(m => m.lan).join("-")}`;
  const previous = before && last ? readLine(before, last) : null;
  const lead = previous?.length === 1 && previous[0].after === line[0].before ? previous : [];
  return { id, line, lead, title: position, note: text("입력한 국면에서 수순을 재현해 보세요.", "Reproduce the line from this position."),
    goal: findMove, phase: text("사용자 퍼즐", "Custom puzzle"), topic: variation };
}

function fromDrill(drill: ReportDrill): Puzzle | null {
  const line = readLine(drill.fen, drill.solution.join(" "));
  if (!line) return null;
  const number = `${drill.move_number}${drill.color === "white" ? "." : "..."}`;
  return {
    id: drillId(drill), line, lead: [], title: text(`${drill.opponent} 상대`, `vs. ${drill.opponent}`),
    note: text(`실전에서는 ${number} ${drill.san} 두었습니다.`, `In the game you played ${number} ${drill.san}.`),
    goal: drill.missed_check ? text("상대의 체크를 고려해 최선의 수를 찾으세요.", "Watch for your opponent’s check. Find the best move.") : findMove,
    phase: labels.mine, topic: text("놓친 수", "Missed move"),
  };
}

export function byId(id: string, drills: Drills, progress: Pick<Progress, "custom">): Puzzle | null {
  if (id === legalMate.id) return legalMate;
  const seed = library.get(id);
  if (seed) return fromSeed(seed);
  if (id.startsWith("lesson:")) {
    const assignment = Number(id.slice(7));
    const lesson = lessons[assignment - 1];
    const step = lesson?.steps.at(-1);
    if (!step) return null;
    return { id, line: step.line, lead: step.last ? [step.last] : [], title: step.name, note: step.note, goal: step.goal,
      assignment, lesson: assignment, phase: labels.lesson, topic: lesson.title };
  }
  const drill = drills.get(id);
  if (drill) return fromDrill(drill);
  const custom = progress.custom[id];
  if (!id.startsWith("custom:") || !custom) return null;
  const puzzle = fromInput(custom.fen, custom.solution);
  return puzzle?.id === id ? puzzle : null;
}

function inDeck(id: string) {
  return id === legalMate.id || library.has(id);
}

export function reviewIds(progress: Progress, drills: Drills) {
  // Keep unavailable attempts in history, but never put a dead end in a run.
  // Built-in puzzles need only an ID lookup, not a replay of the whole library.
  return missed(progress.attempts, drills, id => inDeck(id) || !!byId(id, drills, progress));
}

export function shuffledDeck(theme: string | null, level: number) {
  const ids = catalog.filter(({ themes, rating }) => {
    const difficulty = rating <= 1200 ? 1 : rating <= 1700 ? 2 : 3;
    return (!theme || themes.includes(theme)) && (!level || level === difficulty);
  }).map(seed => seed.id);
  for (let i = ids.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [ids[i], ids[j]] = [ids[j], ids[i]];
  }
  return ids;
}

// A saved shuffle can outlive an entry in the puzzle library.
export function playableRun(run?: TimedRun) {
  return run?.ids.every(inDeck) ? run : undefined;
}

export function startTimed(): TimedRun {
  return { ids: shuffledDeck(null, 0), cursor: 0, score: 0, deadline: Date.now() + roundDuration };
}
