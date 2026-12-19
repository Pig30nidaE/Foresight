"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { getBoardPosts, getForumPosts } from "../api";
import { useTranslation } from "@/shared/lib/i18n";
import { usePgnInput } from "@/features/lab/analysis/usePgnInput";
import { appendMainLine, fromPgn } from "@/features/lab/analysis/game";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { boardAnnotationsToPayload, emptyBoardAnnotations, normalizeBoardAnnotationsFromApi } from "../lib/forumBoardAnnotations";
import { buildPgnFromStartAndUcis, DEFAULT_START_FEN, readPgnRecord, type PgnRecord } from "../lib/forumChess";
import { noPosition, type Attachment } from "../lib/manuscript";
import ForumBoardEditOverlay from "./ForumBoardEditOverlay";

function position(fen: string, pgn: string | null = null): PgnRecord {
  return { fen, start: fen, moves: [], san: [], pgn };
}

// Validate new imports against the same move tree as the lab. Previously
// chess.js read the main line first and the lab parsed variations a second time.
function importedGame(text: string): PgnRecord | null {
  const pgn = text.trim();
  try {
    const { line } = fromPgn(pgn);
    const moves: string[] = [];
    const san: string[] = [];
    for (const { move } of line) {
      if (!move) continue;
      moves.push(move.lan);
      san.push(move.san);
    }
    return { pgn, start: line[0].fen, fen: line[line.length - 1].fen, moves, san };
  } catch {
    return null;
  }
}

function ImportGame({ onImport }: { onImport: (item: PgnRecord) => void }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const { pgn, editPgn, chooseFile, reading, fileError } = usePgnInput("", ko);
  const [q, setQ] = useState("");
  const [search, setSearch] = useState<string>();
  const [error, setError] = useState("");
  const community = useQuery({
    queryKey: ["community", "import", search], enabled: search !== undefined,
    queryFn: async ({ signal }) => {
      const params = { limit: 10, positions: 1, ...(search && { q: search }) };
      const [board, forum] = await Promise.all([getBoardPosts(params, signal), getForumPosts(params, signal)]);
      return [...board.items, ...forum.items];
    },
  });
  function applyPgn(text: string, fallback?: string | null) {
    const game = text ? importedGame(text) : fallback ? position(fallback) : null;
    if (!game || (!game.moves.length && !fallback)) {
      setError(ko ? "PGN을 확인하세요." : "Check the PGN.");
      return;
    }
    setError("");
    onImport(game);
  }
  const button = "rounded border border-chess-border px-2.5 py-1.5 text-sm font-medium hover:bg-chess-elevated";
  return <details className="mb-3 border-b border-chess-border pb-3 text-sm">
    <summary className="cursor-pointer py-1.5 font-semibold">PGN · Community</summary>
    <textarea className="my-2 w-full rounded border border-chess-border p-2 font-mono" aria-label="PGN" aria-busy={reading} rows={4} value={pgn}
      onChange={e => { setError(""); editPgn(e.target.value); }} />
    <div className="flex flex-wrap gap-2">
      <label className={`${button} flex cursor-pointer items-center gap-1 focus-within:ring`}><FileUp size={15} />{ko ? "PGN 파일 선택" : "Choose PGN"}
        <input type="file" accept=".pgn,.txt" className="sr-only" onChange={e => { setError(""); chooseFile(e); }} />
      </label>
      <button type="button" className={button} disabled={reading || !!fileError} onClick={() => applyPgn(pgn)}>{ko ? "기보 적용" : "Apply PGN"}</button>
    </div>
    {(fileError || error) && <p role="alert" className="text-chess-accent">{fileError || error}</p>}
    <div className="my-2 flex gap-2">
      <input type="search" className="min-w-0 flex-1 border-b border-chess-border" aria-label="Community" placeholder="Community" maxLength={100} value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); setSearch(q.trim()); } }} />
      <button type="button" className={button} onClick={() => setSearch(q.trim())}>{ko ? "국면 검색" : "Find position"}</button>
    </div>
    {community.isFetching && <p role="status">{ko ? "검색 중…" : "Searching…"}</p>}
    {community.error && <p role="alert">{apiErrorDetail(community.error)}</p>}
    {community.data?.length === 0 && <p>{ko ? "검색 결과가 없습니다." : "No matching positions."}</p>}
    {community.data?.map(post => <button type="button" key={post.id} className="block w-full truncate py-2 text-left hover:underline"
      onClick={() => applyPgn(post.pgn_text ?? "", post.thumbnail_fen)}>{post.title}</button>)}
  </details>;
}

export default function AttachmentEditor({ initial, onClose, onSave }: { initial: Attachment; onClose: () => void; onSave: (attachment: Attachment) => void }) {
  const { t } = useTranslation();
  const [original, setOriginal] = useState(() =>
    (initial.pgn_text && readPgnRecord(initial.pgn_text)) || position(initial.fen_initial || DEFAULT_START_FEN, initial.pgn_text));
  const [fen, setFen] = useState(original.fen);
  const [start, setStart] = useState(original.start);
  const [moves, setMoves] = useState(original.moves);
  const [record, setRecord] = useState(false);
  const [annotations, setAnnotations] = useState(() => normalizeBoardAnnotationsFromApi(initial.board_annotations));
  const [error, setError] = useState("");
  // Undoing a move can restore the line in a different array. Preserve the raw
  // game (headers, notes and variations) whenever the actual moves still match.
  const sameLine = useMemo(() => start === original.start && (moves === original.moves ||
    (moves.length === original.moves.length && moves.every((move, i) => move === original.moves[i]))), [moves, original, start]);
  function onImport(game: PgnRecord) {
    setRecord(false);
    setOriginal(game);
    setFen(game.fen);
    setStart(game.start);
    setMoves(game.moves);
    setAnnotations(emptyBoardAnnotations());
    setError("");
  }
  function save(san: string[]) {
    let pgn: string | null = null;
    if (sameLine && (record || fen === original.fen)) {
      pgn = original.pgn;
    } else if (original.pgn && start === original.start && moves.length > original.moves.length &&
               original.moves.every((move, i) => moves[i] === move)) {
      try {
        const extended = appendMainLine(original.pgn, original.fen, san.slice(original.moves.length));
        if (!extended.tooLarge) pgn = extended.pgn;
      } catch {
        // Do not silently replace a game we cannot round-trip with just its moves.
      }
    } else if (moves.length) {
      pgn = buildPgnFromStartAndUcis(start, moves);
    }
    if (moves.length && !pgn) { setError(t("forum.error.pgnBuildFailed")); return; }
    onSave({ pgn_text: pgn, fen_initial: pgn || record ? start : fen, board_annotations: boardAnnotationsToPayload(annotations) });
  }
  return <ForumBoardEditOverlay onClose={onClose} onDone={save} boardFen={fen} recordStartFen={start} onBoardFenChange={setFen}
    onDeleteBoard={() => onSave(noPosition)} busy={false} inputClassName="w-full rounded border border-chess-border p-2 text-chess-primary"
    annotations={annotations} onAnnotationsChange={setAnnotations} recordMoves={record} onRecordMovesChange={setRecord}
    moveUcis={moves} onMoveUcisChange={setMoves} onRecordStartFenChange={setStart}
    originalLine={sameLine ? original : undefined} error={error}
    importTools={<ImportGame onImport={onImport} />} />;
}
