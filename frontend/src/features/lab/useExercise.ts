import { useEffect, useState } from "react";
import type { Move } from "chess.js";
import type { Attempt } from "./PracticeProgress";

export type ExerciseProgress = {
  played: Move[];
  solved: boolean;
  revealed: boolean;
  reviewPly?: number;
  setReviewPly: (ply: number) => void;
  mistake: Move | null;
  expected: Move;
  hint: number;
  waiting: boolean;
  assisted: boolean;
};

// Even plies belong to the learner. The line is validated before starting an exercise.
export function useExercise(line: Move[], onFinish: (result: Attempt["result"]) => void) {
  const [played, setPlayed] = useState<Move[]>([]);
  const [mistake, setMistake] = useState<Move | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [hint, setHint] = useState(0);
  const [assisted, setAssisted] = useState(false);
  const [reviewPly, setReviewPly] = useState<number>();
  const last = played.at(-1);
  const solved = !revealed && (played.length === line.length || !!last?.san.endsWith("#"));
  const waiting = !solved && !revealed && played.length % 2 === 1;
  const active = !solved && !revealed && !waiting && !mistake;
  const expected = line[played.length];
  const visible = reviewPly === undefined ? last : played[reviewPly - 1];
  const current = mistake ?? visible;

  useEffect(() => {
    if (!waiting) return;
    const id = window.setTimeout(() => setPlayed(moves => [...moves, expected]), 380);
    return () => window.clearTimeout(id);
  }, [waiting, expected]);

  function play(move: Move) {
    if (!active) return false;
    const mate = move.san.endsWith("#");
    if (move.lan !== expected.lan && !mate) {
      setMistake(move);
      onFinish("miss");
    } else {
      setPlayed([...played, move]);
      if (mate || played.length + 2 >= line.length) onFinish(assisted ? "assisted" : "solved");
    }
    setHint(0);
    return true;
  }

  function reveal() {
    if (!mistake) onFinish("revealed");
    setMistake(null);
    setHint(0);
    setPlayed(line);
    setRevealed(true);
  }

  function retry() {
    setMistake(null);
    setHint(0);
    if (mistake) return;
    setAssisted(false);
    setRevealed(false);
    setPlayed([]);
    setReviewPly(undefined);
  }

  function showHint() {
    setHint(hint ? 0 : 1);
    setAssisted(true);
  }

  return {
    played, current, fen: current?.after ?? line[0].before, active, solved, mistake, revealed, waiting,
    hint, assisted, expected, play, retry, reveal, showHint, reviewPly, setReviewPly,
  };
}
