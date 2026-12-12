import { inspectSummary, validateVariation } from "./variations.mjs";

/** Scrubbing must not reveal the end-of-turn answer or later evidence. */
export function atReceipt(record, index) {
  if (index === null || !record) return record;
  const { attempt, chunks, requested, text } = record;
  return { attempt, chunks, requested, text: text.slice(0, chunks[index - 1]?.end ?? 0) };
}

export function analysisAt(rootFen, record, played, review) {
  const { lines, issues, preferred } = inspectSummary(rootFen, record ? [record] : []);
  const candidates = lines.map(line => ({ id: `text:${line.start}`, moves: line.moves, evidence: line }));
  let rejected = record?.analysis?.rejected ?? 0;
  for (const branch of record?.analysis?.lines ?? []) {
    const moves = validateVariation(rootFen, branch);
    if (!moves.length || moves.length !== branch.length) { rejected++; continue; }
    const key = moves.map(move => move.uci).join(" ");
    const duplicate = candidates.find(candidate => candidate.moves.length === moves.length &&
      candidate.moves.every((move, i) => move.uci === moves[i].uci));
    if (duplicate) duplicate.json = branch;
    else candidates.push({ id: `json:${key}`, moves, json: branch });
  }
  const references = [];
  const actual = played && validateVariation(rootFen, [played])[0];
  if (actual) {
    references.push({ id: "played", moves: [actual] });
    if (review?.best_uci && review.best_uci !== played) {
      const moves = validateVariation(rootFen, [review.best_uci]);
      if (moves.length) references.push({ id: "best", moves });
    }
    if (review?.pv?.[0] === played && review.pv.length > 1) {
      const moves = validateVariation(rootFen, review.pv);
      if (moves.length > 1) references.push({ id: "reply", moves });
    }
  }
  const notes = issues.map(issue => ({ id: `note:${issue.start}:${issue.end}`, moves: [], evidence: issue }));
  // A later mention of just the first move is still selectable evidence, not a new branch.
  const sequence = candidates.filter(c => !candidates.some(other => other.moves.length > c.moves.length &&
    c.moves.every((m, i) => m.uci === other.moves[i].uci)));
  // A root move may occur in several branches. Only an explicit preference or
  // the played move is a choice; autoplay and engine suggestions are not votes.
  const roots = new Map();
  for (const branch of sequence) {
    const move = branch.moves[0];
    if (!roots.has(move.uci)) roots.set(move.uci, { move, id: branch.id, status: "considering" });
  }
  for (const note of notes) {
    const move = note.evidence.move;
    if (move) roots.set(move.uci, { move, id: note.id, status: "rejected" });
  }
  if (actual) {
    for (const option of roots.values()) {
      if (option.status === "considering") option.status = "alternative";
    }
    const chosen = roots.get(actual.uci);
    roots.set(actual.uci, { move: actual, id: chosen?.status === "alternative" ? chosen.id : "played", status: "played" });
  } else if (preferred) {
    const choice = candidates.find(c => c.moves[0].uci === preferred);
    if (choice) roots.set(preferred, { move: choice.moves[0], id: choice.id, status: "preferred" });
  }
  return { candidates, sequence, references, notes, actual, rejected, choices: [...roots.values()] };
}

export const initialCursor = { id: null, step: 0, done: {}, mode: "follow" };

/** Queue only model lines. A reference or a discarded claim requires manual selection. */
export function frameFor(cursor, analysis, follow) {
  const { candidates, references, notes } = analysis;
  const { id, step, done, mode } = cursor;
  const queue = mode === "queue" || (mode === "follow" && follow);
  const chosen = id && (candidates.find(c => c.id === id) ?? references.find(c => c.id === id) ?? notes.find(c => c.id === id));
  // Streaming can extend a previously completed line at the same text offset.
  const upcoming = queue && analysis.sequence.find(c => (done[c.id] ?? 0) < c.moves.length);
  const line = chosen || upcoming || references[0] || candidates[0] || notes[0];
  return {
    line,
    step: chosen ? Math.min(step, chosen.moves.length) : 0,
    running: !!(line?.moves.length && (mode === "once" && chosen || queue && (chosen || upcoming))),
  };
}

export function advance(cursor, id, step, length) {
  if (step < length) return { ...cursor, id, step: step + 1 };
  if (cursor.mode === "once") return { ...cursor, id, step: 0, mode: "rest" };
  return { ...cursor, id: null, step: 0, done: { ...cursor.done, [id]: length } };
}

// Playback highlights are not model preferences. Only settle alternatives once
// all branches have returned to the root, with the accepted move always last.
export function choiceFrame(analysis, cursor, active, answer, lit) {
  const reviewed = new Map();
  for (const branch of analysis.sequence) {
    const uci = branch.moves[0].uci;
    const complete = cursor.done[branch.id] >= branch.moves.length;
    reviewed.set(uci, complete && reviewed.get(uci) !== false);
  }
  const deciding = answer && !active;
  let stages = 0;
  const choices = analysis.choices.map(choice => {
    const { uci } = choice.move;
    if (uci === active) return { ...choice, status: "reviewing" };
    if (reviewed.get(uci) === false) return { ...choice, status: "considering" };
    if (choice.status === "rejected") return choice;
    if (deciding && uci !== answer.uci) {
      stages++;
      if (stages <= lit) return { ...choice, status: "alternative" };
    }
    if (choice.status === "preferred" && reviewed.has(uci)) return choice;
    return { ...choice, status: reviewed.has(uci) ? "reviewed" : "considering" };
  });
  if (deciding) {
    stages++;
    if (stages <= lit) {
      const winner = choices.findIndex(choice => choice.move.uci === answer.uci);
      if (winner >= 0) choices[winner] = { ...choices[winner], status: "played" };
      else choices.push({ id: "played", move: answer, status: "played" });
    }
  }
  return { choices, remaining: stages - lit };
}

/** Literal SAN/UCI mentions, not a claim that two positions or plans are the same. */
export function mentionsOf(history, move) {
  const san = move.san.replace(/[+#]$/, "");
  const notation = new RegExp(`(?<![\\p{L}\\p{N}_-])(?:${san}|${move.uci})(?![\\p{L}\\p{N}_=-])`, "u");
  return history.filter(({ attempts }) => attempts.some(a => notation.test(a.text) ||
    a.analysis?.lines.some(branch => branch.includes(move.uci))));
}
