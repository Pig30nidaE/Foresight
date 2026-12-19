export type Attempt = {
  id: string;
  at: number;
  result: "solved" | "assisted" | "miss" | "revealed";
};
export type TimedRun = { deadline: number; ids: string[]; cursor: number; score: number; lastResult?: Attempt["result"] };
type LessonProgress = { step: number; done: number[] };
export type Progress = {
  lastLesson: number;
  lessons: Record<number, LessonProgress>;
  attempts: Attempt[];
  custom: Record<string, { fen: string; solution: string }>;
  best: number;
  timed?: TimedRun;
};

export const initial: Progress = { lastLesson: 3, lessons: {}, attempts: [], custom: {}, best: 0 };
export const roundDuration = 180_000;

function index(n: number, size: number) {
  return Number.isInteger(n) && n >= 0 && n < size;
}

function result(value: unknown) {
  return value === "solved" || value === "assisted" || value === "miss" || value === "revealed";
}

function validAttempt(attempt: Attempt) {
  return typeof attempt?.id === "string" && attempt.id.length > 0 && result(attempt.result)
    && Number.isInteger(attempt.at) && attempt.at >= 0 && attempt.at <= 8_640_000_000_000_000;
}

// Recover independent parts of a device save, including progress written before
// a lesson changed length. Parsing a chapter or puzzle must not depend on another.
export function readProgress(raw: string, steps: readonly number[], now: number): Progress {
  const data: Progress = JSON.parse(raw);
  if (!data || typeof data !== "object" || Array.isArray(data)) return initial;
  const progress: Progress = { ...initial, lessons: {}, custom: {} };
  if (Number.isInteger(data.lastLesson) && index(data.lastLesson - 1, steps.length)) progress.lastLesson = data.lastLesson;
  if (Number.isSafeInteger(data.best) && data.best >= 0) progress.best = data.best;
  if (Array.isArray(data.attempts)) {
    progress.attempts = data.attempts.every(validAttempt) ? data.attempts : data.attempts.filter(validAttempt);
  }
  for (let id = 1; id <= steps.length; id++) {
    const entry = data.lessons?.[id];
    if (!entry) continue;
    const count = steps[id - 1];
    const done = Array.isArray(entry.done) ? [...new Set(entry.done.filter(n => index(n, count)))] : [];
    progress.lessons[id] = { step: index(entry.step, count) ? entry.step : 0, done };
  }
  if (data.custom && typeof data.custom === "object") {
    for (const id in data.custom) {
      const puzzle = data.custom[id];
      if (id.startsWith("custom:") && typeof puzzle?.fen === "string" && typeof puzzle.solution === "string") {
        progress.custom[id] = puzzle;
      }
    }
  }
  const run = data.timed;
  if (run && Array.isArray(run.ids) && run.ids.length && run.ids.every(id => typeof id === "string" && id.length)
      && Number.isSafeInteger(run.deadline) && run.deadline > 0 && run.deadline <= now + roundDuration
      && index(run.cursor, run.ids.length + 1) && index(run.score, run.cursor + 1)
      && (run.lastResult === undefined || result(run.lastResult))) {
    progress.timed = run;
    progress.best = Math.max(progress.best, run.score);
  }
  return progress;
}
