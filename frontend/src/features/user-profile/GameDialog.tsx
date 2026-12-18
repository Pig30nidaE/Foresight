import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ExternalLink, Trash2 } from "lucide-react";
import { fromPgn, moveLabel } from "@/features/lab/analysis/game";
import { useAnalysisQueue } from "@/features/dashboard/contexts/AnalysisQueueContext";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { formatPostDateTime } from "@/shared/lib/formatLocaleDate";
import { buildGameAnalysisHrefFromDashboard } from "@/shared/lib/gameAnalysisHref";
import { useTranslation } from "@/shared/lib/i18n";
import { deleteMyAnalyzedGame, getMyAnalyzedGame } from "./api";
import { ErrorMessage, Loading, ProfileDialog, profileToken, shortDate } from "./controls";
import type { SavedAnalyzedGameItem } from "./types";
import ui from "./profile.module.css";
import styles from "./games.module.css";

export function Side({ color }: { color: SavedAnalyzedGameItem["color"] }) {
  const ko = useTranslation().language === "ko";
  if (!color) return null;
  return <Image width={20} height={20} src={`/chess/pieces/${color === "white" ? "wP" : "bP"}.svg`} className="shrink-0" unoptimized alt={ko ? (color === "white" ? "백" : "흑") : color} />;
}

export function GameResult({ result }: { result: SavedAnalyzedGameItem["result"] }) {
  const ko = useTranslation().language === "ko";
  const names = ko ? { win: "승", draw: "무", loss: "패" } : { win: "Win", draw: "Draw", loss: "Loss" };
  return <b className={styles.result} data-result={result}>{result ? names[result] : "—"}</b>;
}

function Replay({ pgn, start, game }: { pgn: string; start: number | null; game: SavedAnalyzedGameItem }) {
  const ko = useTranslation().language === "ko";
  const [analysis] = useState(() => {
    try { return fromPgn(pgn, start ?? undefined); }
    catch { return null; }
  });
  const [ply, setPly] = useState(analysis?.ply ?? 0);
  if (!analysis) return <p className="py-4 text-chess-muted">{ko ? "기보를 재생할 수 없습니다." : "This score cannot be replayed."}</p>;
  const position = analysis.line[ply];
  const move = position.move ? moveLabel(position.move) : (ko ? "시작 국면" : "Starting position");
  return (
    <>
      <PositionThumbnail fen={position.fen} lastMove={position.move} orientation={game.color ?? "white"} label={move} />
      <div className="flex min-h-[60px] items-center gap-2 border-b border-chess-border">
        <strong className="mr-auto text-xl text-chess-analysis" aria-live="polite">{move}</strong>
        <button type="button" className={ui.icon} disabled={!ply} onClick={() => setPly(ply - 1)} aria-label={ko ? "이전 수" : "Previous move"}><ChevronLeft size={18} /></button>
        <button type="button" className={ui.icon} disabled={ply === analysis.line.length - 1} onClick={() => setPly(ply + 1)} aria-label={ko ? "다음 수" : "Next move"}><ChevronRight size={18} /></button>
        <Link className={ui.icon} href={`/lab/analysis?review=${encodeURIComponent(game.id)}&ply=${ply}`} aria-label={ko ? "분석판에서 열기" : "Open on analysis board"}><ExternalLink size={17} /></Link>
      </div>
    </>
  );
}

export default function GameDialog({ userId, game, onClose, onDeleted }: {
  userId: string; game: SavedAnalyzedGameItem; onClose: () => void; onDeleted: () => void;
}) {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const client = useQueryClient();
  const { forgetReview } = useAnalysisQueue();
  const detail = useQuery({
    queryKey: ["saved-game", userId, game.id],
    queryFn: async ({ signal }) => getMyAnalyzedGame(await profileToken(), game.id, signal),
    enabled: game.has_pgn,
    gcTime: 0,
  });
  const remove = useMutation({
    mutationFn: async () => deleteMyAnalyzedGame(await profileToken(), game.id),
    onSuccess: () => {
      forgetReview(game.platform, game.game_id, game.depth);
      onDeleted();
      void client.invalidateQueries({ queryKey: ["analyzed-games", userId] });
      void client.invalidateQueries({ queryKey: ["analysis-report", userId] });
      void client.invalidateQueries({ queryKey: ["lab-drills"] });
      void client.invalidateQueries({ queryKey: ["reviewed-games"] });
    },
  });
  const href = game.has_pgn ? `/game-analysis?saved=${encodeURIComponent(game.id)}`
    : buildGameAnalysisHrefFromDashboard(game.dashboard_href, game.game_id, game.depth, game.played_at);
  const opponentColor = game.color === "white" ? "black" : game.color === "black" ? "white" : null;
  return (
    <ProfileDialog title={game.opponent ?? game.label} width={432} onClose={onClose}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-sm text-chess-muted">
        <span>{game.opening}</span><GameResult result={game.result} />
        <span>{game.time_control && `${game.time_control}　/　`}{shortDate(game.played_at ?? game.analyzed_at)}</span>
      </div>
      {game.has_pgn && (detail.isPending ? <Loading /> : detail.isError ? <ErrorMessage error={detail.error}
        fallback={ko ? "기보를 불러오지 못했습니다." : "Could not load the game record."} retry={detail.refetch} /> :
        detail.data.pgn && <Replay game={game} pgn={detail.data.pgn} start={detail.data.highlight_ply} />)}
      {game.accuracy !== null && (
        <div className="flex min-h-[56px] flex-wrap items-center justify-between gap-3 text-sm">
          <b>{ko ? "정확도" : "Accuracy"}</b>
          <span className="flex items-center gap-1"><Side color={game.color} />{ko ? "선수" : "Player"} <b>{game.accuracy.toFixed(1)}%</b></span>
          {detail.data?.opponent_accuracy != null && <span className="flex items-center gap-1"><Side color={opponentColor} />{ko ? "상대" : "Opponent"} <b>{detail.data.opponent_accuracy.toFixed(1)}%</b></span>}
        </div>
      )}
      <p className="mb-3 text-xs text-chess-muted">{t("mypage.analyzedGameDepth").replace("{depth}", String(game.depth))} · {formatPostDateTime(game.analyzed_at, language)}</p>
      <ErrorMessage error={remove.error} fallback={ko ? "분석 기록 삭제 여부를 확인하지 못했습니다." : "Could not confirm deletion of the analysis."} />
      <footer className="flex items-center justify-between gap-2">
        <button className={ui.icon} disabled={remove.isPending} onClick={() => { if (window.confirm(t("mypage.analyzedGameDeleteConfirm"))) remove.mutate(); }} aria-label={t("mypage.analyzedGameDelete")}><Trash2 size={17} /></button>
        <Link href={href} target="_blank" rel="noopener noreferrer" className={ui.primary}>{ko ? "분석 보기" : "Open review"}<ExternalLink size={16} /></Link>
      </footer>
    </ProfileDialog>
  );
}
