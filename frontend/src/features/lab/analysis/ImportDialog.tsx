import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { getForumPosts } from "@/features/community/api";
import { exportPgn, fromFen, fromPgn, type Analysis } from "./game";
import { usePgnInput } from "./usePgnInput";
import { studyTransferError } from "./Transfer";
import Dialog from "./Dialog";
import Glyph from "./Glyph";
import styles from "./dialog.module.css";

type Source = "PGN" | "FEN" | "Community";

function preview(game: Analysis, ko: boolean, source: Source) {
  if (source === "Community") return ko ? "원문은 바꾸지 않고 사본을 엽니다." : "Open a copy without changing the original.";
  const { line, headers } = game;
  const [, turn, , , , number] = line[0].fen.split(" ");
  if (source === "FEN") {
    if (ko) return `${turn === "w" ? "백" : "흑"} 차례　/　${number}번째 수`;
    return `${turn === "w" ? "White" : "Black"} to move　/　Move ${number}`;
  }
  const last = line.at(-1)?.move;
  const count = last ? last.number - Number(number) + 1 : 0;
  const result = ({ "1-0": ko ? "백 승" : "White wins", "0-1": ko ? "흑 승" : "Black wins", "1/2-1/2": ko ? "무승부" : "Draw" } as Record<string, string>)[headers.Result];
  return `${ko ? `${count}수` : `${count} ${count === 1 ? "move" : "moves"}`}${result ? `, ${result}` : ""}${headers.Opening ? `　/　${headers.Opening}` : ""}`;
}

export default function ImportDialog({ game, onChange, onClose }: {
  game: Analysis;
  onChange: (game: Analysis) => void;
  onClose: () => void;
}) {
  const ko = useSettings().language === "ko";
  const [tab, setTab] = useState<Source>("PGN");
  const { pgn, editPgn, chooseFile, reading, fileError } = usePgnInput(() => exportPgn(game).pgn, ko);
  const [fen, setFen] = useState(game.line[game.ply].fen);
  const [openError, setOpenError] = useState<{ source: Analysis | null; message: string }>();
  const [input, setInput] = useState("");
  const [q, setQuery] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const community = tab === "Community";
  const isPgn = tab === "PGN";
  const search = useQuery({
    queryKey: ["lab", "forum", q], enabled: community, retry: false,
    queryFn: ({ signal }) => getForumPosts({ positions: 1, limit: 30, ...(q && { q }) }, signal),
  });
  useEffect(() => {
    const timer = setTimeout(() => setQuery(input.trim()), 250);
    return () => clearTimeout(timer);
  }, [input]);
  const posts = search.isError ? undefined : search.data?.items;
  const post = (selected && posts?.find(item => item.id === selected)) || posts?.[0];
  const parsed = useMemo(() => {
    try {
      if (community) {
        if (!post || input.trim() !== q) return null;
        const copy = post.pgn_text ? fromPgn(post.pgn_text, post.paper?.ply ?? undefined) : fromFen(post.thumbnail_fen || "");
        return { ...copy, title: post.title };
      }
      if (isPgn) return fromPgn(pgn);
      return fromFen(fen);
    } catch {
      return null;
    }
  }, [community, isPgn, fen, pgn, post, input, q]);

  function open(next: Analysis) {
    try {
      onChange(next);
    } catch (error) {
      setOpenError({ source: parsed, message: studyTransferError(error, ko) });
    }
  }

  const importLabel = ko ? "분석에서 열기" : "Open in analysis";
  const cancel = ko ? "취소" : "Cancel";
  const pickFile = ko ? "PGN 파일 선택" : "Select PGN file";
  const waiting = community && (search.isPending || input.trim() !== q);
  return <Dialog kind="import" title={ko ? "가져오기" : "Import"} onClose={onClose}>
    <div className={styles.tabs}>
      {(["PGN", "FEN", "Community"] as const).map(source => <button key={source} type="button" aria-pressed={tab === source}
        onClick={() => setTab(source)}>{source}</button>)}
    </div>
    {community ? <>
      <label className={styles.lookup}>
        <Glyph name="search" />
        <input type="search" value={input} maxLength={100} placeholder={ko ? "다른 연구 찾기" : "Find another study"}
          onChange={event => { setSelected(null); setInput(event.target.value); }} />
      </label>
      {waiting ? <p role="status">{ko ? "검색 중…" : "Searching…"}</p> : search.isError
        ? <button onClick={() => search.refetch()}>{ko ? "연구 불러오기 실패 · 다시 시도" : "Could not load studies · Retry"}</button>
        : post && posts ? <div className={styles.preview}>
          <div className={styles.mini}>{parsed && <PositionThumbnail fen={parsed.line[parsed.ply].fen} />}</div>
          <div className={styles.meta}>
            <select value={post.id} onChange={event => setSelected(event.target.value)} aria-label={ko ? "연구 선택" : "Choose a study"}>
              {posts.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
            <span>{post.author.display_name}　/　{post.pgn_text ? "PGN" : "FEN"}</span>
          </div>
        </div> : <p>{ko ? "해당하는 연구가 없습니다." : "No studies found."}</p>}
    </> : <div className={styles.editor}>
      <textarea value={isPgn ? pgn : fen} aria-label={tab} spellCheck={false} aria-busy={isPgn && reading}
        onChange={event => (isPgn ? editPgn : setFen)(event.target.value)} />
      {isPgn && <>
        <input hidden ref={file} type="file" accept=".pgn,text/plain,application/x-chess-pgn" onChange={chooseFile} />
        <button type="button" title={pickFile} aria-label={pickFile} onClick={() => file.current?.click()}><Glyph name="file" /></button>
      </>}
    </div>}
    {isPgn && reading ? <p role="status" className={styles.detail}>{ko ? "불러오는 중…" : "Loading…"}</p>
      : isPgn && fileError ? <p role="alert" className={styles.error}>{fileError}</p>
      : parsed ? <p className={styles.detail} role="status">{preview(parsed, ko, tab)}</p>
      : (!community || (!waiting && post)) && <p className={styles.error} role="alert">{ko ? "유효한 기보 또는 국면을 입력하세요." : "Enter a valid game or position."}</p>}
    {openError && openError.source === parsed && <p className={styles.error} role="alert">{openError.message}</p>}
    <div className={styles.actions}>
      <button type="button" onClick={onClose} title={cancel} aria-label={cancel}><Glyph name="cancel" /></button>
      <button type="button" className={styles.text} onClick={() => open(fromFen())}>{ko ? "새 기보" : "New game"}</button>
      <button type="button" className={styles.primary} disabled={!parsed || (isPgn && (reading || !!fileError))} title={importLabel} aria-label={importLabel}
        onClick={() => parsed && open(parsed)}><Glyph name="analyse" /></button>
    </div>
  </Dialog>;
}
