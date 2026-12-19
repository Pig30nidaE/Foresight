import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Search, X } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { parseReviewDepth, REVIEW_DEPTHS } from "@/shared/lib/gameAnalysisHref";
import { getMyAnalyzedGames } from "./api";
import { ErrorMessage, Loading, Pager, profileToken, shortDate } from "./controls";
import GameDialog, { GameResult, Side } from "./GameDialog";
import ui from "./profile.module.css";
import styles from "./games.module.css";

const pageSize = 8;

export default function Games({ userId }: { userId: string }) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const [page, setPage] = useState(1);
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [depth, setDepth] = useState<number>();
  const [filters, setFilters] = useState(false);
  const [selectedId, setSelected] = useState<string | null>(null);
  const games = useQuery({
    queryKey: ["analyzed-games", userId, page, query, depth],
    queryFn: async ({ signal }) => getMyAnalyzedGames(await profileToken(), page, pageSize, query, depth, signal),
  });
  const selected = selectedId ? games.data?.items.find(game => game.id === selectedId) : null;
  if (selectedId && games.data && !selected) setSelected(null);
  if (games.data && page > 1 && !games.data.items.length) {
    setPage(Math.max(1, Math.ceil(games.data.total / pageSize)));
  }
  const filtered = !!query || !!depth;
  return (
    <section className="pt-6">
      <header className="flex min-h-[68px] items-center justify-between gap-2">
        <h2 className="text-xl font-bold tracking-tight sm:text-[28px]">{ko ? "분석한 대국" : "Analyzed games"}</h2>
        <div className="flex items-center gap-3 text-sm font-medium text-chess-muted">
          <button type="button" className={ui.icon} aria-expanded={filters} aria-label={t("mypage.analyzedGameSearch")} onClick={() => setFilters(!filters)}>
            {filters ? <X size={18} /> : <Search size={18} />}
          </button>
          {games.data && <span>{ko ? `${filtered ? "검색 결과" : "전체"} ${games.data.total}판`
            : `${games.data.total} ${filtered ? "result" : "game"}${games.data.total === 1 ? "" : "s"}`}</span>}
        </div>
      </header>
      {(filters || filtered) && (
        <form className="mb-3 flex flex-wrap items-center gap-2 text-sm" onSubmit={(event) => { event.preventDefault(); setPage(1); setQuery(input.trim()); }}>
          {filters && <>
            <input className={`${ui.field} min-w-36 flex-1`} type="search" maxLength={100} aria-label={t("mypage.analyzedGameSearch")}
              placeholder={ko ? "상대, 날짜, 이벤트" : "Opponent, date, event"} value={input}
              onChange={(e) => {
                setInput(e.target.value);
                if (!e.target.value && query) {
                  setQuery("");
                  setPage(1);
                }
              }} />
            <label><select className={ui.field} value={depth ?? ""} aria-label={t("mypage.analyzedGameDepthFilter")} onChange={(e) => { setPage(1); setDepth(parseReviewDepth(e.target.value)); }}>
              <option value="">{t("mypage.analyzedGameDepthAll")}</option>
              {REVIEW_DEPTHS.map((value) => <option value={value} key={value}>D{value}</option>)}
            </select></label>
            <button className={ui.primary} type="submit">{t("mypage.analyzedGameSearch")}</button>
          </>}
          {filtered && !filters && <span>{query} {depth && `D${depth}`}</span>}
          <button type="button" className={ui.secondary} onClick={() => { setPage(1); setInput(""); setQuery(""); setDepth(undefined); }}>{t("mypage.analyzedGameSearchClear")}</button>
          {filters && <p className="w-full text-xs text-chess-muted">{t("mypage.analyzedGamesHint")} {t("mypage.analyzedGameSearchHint")}</p>}
        </form>
      )}
      <div className={styles.labels}>
        <span>{ko ? "날짜" : "Date"}</span><span>{ko ? "상대" : "Opponent"}</span><span>{ko ? "오프닝" : "Opening"}</span>
        <span>{ko ? "시간" : "Time"}</span><span>{ko ? "결과" : "Result"}</span><span>{ko ? "정확도" : "Accuracy"}</span>
      </div>
      {games.isPending ? <Loading /> : games.isError ? <ErrorMessage error={games.error} retry={games.refetch} /> : (
        <>
          {!games.data.items.length && (
            <div className={ui.empty}>
              {t(filtered ? "mypage.noAnalyzedGamesBySearch" : "mypage.noAnalyzedGames")}
              {!filtered && <Link href="/">{ko ? "대국 찾기" : "Find games"}</Link>}
            </div>
          )}
          {games.data.items.map((game) => (
            <button type="button" key={game.id} className={styles.row} onClick={() => setSelected(game.id)} aria-haspopup="dialog" title={`${game.label} · D${game.depth}`}>
              <time dateTime={game.played_at ?? game.analyzed_at}>{shortDate(game.played_at ?? game.analyzed_at)}</time>
              <strong><Side color={game.color} /><span>{game.opponent ?? game.label}</span></strong>
              <span>{game.opening ?? `D${game.depth}`}</span><span>{game.time_control ?? "—"}</span>
              <GameResult result={game.result} />
              <b>{game.accuracy === null ? "—" : `${game.accuracy.toFixed(1)}%`}</b><ChevronRight size={17} />
            </button>
          ))}
          <Pager page={page} size={pageSize} total={games.data.total} onPage={setPage} />
        </>
      )}
      {selected && <GameDialog userId={userId} game={selected} onClose={() => setSelected(null)} onDeleted={() => {
        setSelected(null);
        if (games.data?.items.length === 1 && page > 1) setPage(page - 1);
      }} />}
    </section>
  );
}
