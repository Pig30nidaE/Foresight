"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { getBoardPosts, getForumPosts } from "../api";
import { useTranslation } from "@/shared/lib/i18n";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { boardAnnotationsToPayload, emptyBoardAnnotations, normalizeBoardAnnotationsFromApi } from "../lib/forumBoardAnnotations";
import { buildPgnFromStartAndUcis, DEFAULT_START_FEN, fenAfterUcis, getFinalFenFromPgn, startFenMatchingPgnUcis, ucisFromPgnText } from "../lib/forumChess";
import { noPosition, type Attachment } from "../lib/manuscript";
import ForumBoardEditOverlay from "./ForumBoardEditOverlay";

function gameState(attachment: Attachment) {
  const pgn = attachment.pgn_text;
  const fen = getFinalFenFromPgn(pgn) || attachment.fen_initial || DEFAULT_START_FEN;
  const start = pgn ? startFenMatchingPgnUcis(pgn) || attachment.fen_initial || fen : fen;
  return { fen, start, moves: pgn ? ucisFromPgnText(pgn) ?? [] : [], pgn };
}

function ImportGame({ onImport }: { onImport: (item: Attachment) => void }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const [pgn, setPgn] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState<string>();
  const [error, setError] = useState("");
  const community = useQuery({
    queryKey: ["community", "import", search], enabled: search !== undefined,
    queryFn: async () => {
      const params = { limit: 10, positions: 1, ...(search && { q: search }) };
      const [board, forum] = await Promise.all([getBoardPosts(params), getForumPosts(params)]);
      return [...board.items, ...forum.items];
    },
  });
  const button = "rounded border border-chess-border px-2.5 py-1.5 text-sm font-medium hover:bg-chess-elevated";
  return <details className="mb-3 border-b border-chess-border pb-3 text-sm">
    <summary className="cursor-pointer py-1.5 font-semibold">PGN · Community</summary>
    <textarea className="my-2 w-full rounded border border-chess-border p-2 font-mono" aria-label="PGN" rows={4} value={pgn} maxLength={200000} onChange={e => setPgn(e.target.value)} />
    <div className="flex flex-wrap gap-2">
      <label className={`${button} flex cursor-pointer items-center gap-1 focus-within:ring`}><FileUp size={15} />{ko ? "PGN 파일 선택" : "Choose PGN"}
        <input type="file" accept=".pgn,.txt" className="sr-only" onChange={async e => {
          const file = e.target.files?.[0];
          if (!file) return;
          if (file.size > 800000) { setError(ko ? "파일이 너무 큽니다." : "File too large."); return; }
          try { setPgn(await file.text()); } catch (err) { setError(apiErrorDetail(err)); }
        }} />
      </label>
      <button type="button" className={button} onClick={() => {
        if (pgn.length > 200000 || !ucisFromPgnText(pgn)?.length) { setError(ko ? "PGN을 확인하세요." : "Check the PGN."); return; }
        setError("");
        onImport({ ...noPosition, pgn_text: pgn.trim(), fen_initial: startFenMatchingPgnUcis(pgn) });
      }}>{ko ? "기보 적용" : "Apply PGN"}</button>
    </div>
    {error && <p role="alert" className="text-chess-accent">{error}</p>}
    <div className="my-2 flex gap-2">
      <input type="search" className="min-w-0 flex-1 border-b border-chess-border" aria-label="Community" placeholder="Community" maxLength={100} value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); setSearch(q.trim()); } }} />
      <button type="button" className={button} onClick={() => setSearch(q.trim())}>{ko ? "국면 검색" : "Find position"}</button>
    </div>
    {community.isFetching && <p role="status">{ko ? "검색 중…" : "Searching…"}</p>}
    {community.error && <p role="alert">{apiErrorDetail(community.error)}</p>}
    {community.data?.length === 0 && <p>{ko ? "검색 결과가 없습니다." : "No matching positions."}</p>}
    {community.data?.map(post => <button type="button" key={post.id} className="block w-full truncate py-2 text-left hover:underline"
      onClick={() => onImport({ ...noPosition, pgn_text: post.pgn_text || null, fen_initial: post.thumbnail_fen || null })}>{post.title}</button>)}
  </details>;
}

export default function AttachmentEditor({ initial, onClose, onSave }: { initial: Attachment; onClose: () => void; onSave: (attachment: Attachment) => void }) {
  const { t } = useTranslation();
  const [original, setOriginal] = useState(() => gameState(initial));
  const [fen, setFen] = useState(original.fen);
  const [start, setStart] = useState(original.start);
  const [moves, setMoves] = useState(original.moves);
  const [record, setRecord] = useState(false);
  const [annotations, setAnnotations] = useState(() => normalizeBoardAnnotationsFromApi(initial.board_annotations));
  const [error, setError] = useState("");
  const final = useMemo(() => moves.length ? fenAfterUcis(start, moves) : null, [moves, start]);
  function onImport(item: Attachment) {
    const game = gameState(item);
    setRecord(false);
    setOriginal(game);
    setFen(game.fen);
    setStart(game.start);
    setMoves(game.moves);
    setAnnotations(emptyBoardAnnotations());
    setError("");
  }
  function save() {
    const unchanged = original.moves === moves && start === original.start && (record || fen === original.fen);
    const pgn = unchanged ? original.pgn : moves.length ? buildPgnFromStartAndUcis(start, moves) : null;
    if (moves.length && (!pgn || !final)) { setError(t("forum.error.pgnBuildFailed")); return; }
    onSave({ pgn_text: pgn, fen_initial: pgn || record ? start : fen, board_annotations: boardAnnotationsToPayload(annotations) });
  }
  return <ForumBoardEditOverlay open onClose={onClose} onDone={save} boardFen={fen} recordStartFen={start} onBoardFenChange={setFen}
    onDeleteBoard={() => onSave(noPosition)} busy={false} inputClassName="w-full rounded border border-chess-border p-2 text-chess-primary"
    annotations={annotations} onAnnotationsChange={setAnnotations} recordMoves={record} onRecordMovesChange={setRecord}
    moveUcis={moves} onMoveUcisChange={setMoves} onRecordStartFenChange={setStart}
    recordingStartHint={start} preserveMovesWhenEnteringRecord={moves.length > 0} error={error}
    importTools={<ImportGame onImport={onImport} />} />;
}
