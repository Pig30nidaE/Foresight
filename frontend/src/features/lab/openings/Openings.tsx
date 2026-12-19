"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import api from "@/shared/lib/api";
import Glyph from "../analysis/Glyph";
import { analysisHref, featured, openingCards, type BookEntry, type OpeningCardData } from "./lines";
import styles from "./openings.module.css";

type Page = { items: BookEntry[]; total: number };

function replaceSearch(query: string) {
  const url = new URL(window.location.href);
  url.searchParams.delete("eco");
  if (query) url.searchParams.set("q", query);
  else url.searchParams.delete("q");
  // Restore the search on Back without adding a history entry per keystroke.
  window.history.replaceState(null, "", url);
}

function Search({ ko }: { ko: boolean }) {
  const router = useRouter();
  const params = useSearchParams();
  const query = (params.get("q") ?? params.get("eco") ?? "").slice(0, 200).trim();
  const [input, setInput] = useState(query);
  const [previous, setPrevious] = useState(query);
  if (query !== previous) {
    setPrevious(query);
    if (query !== input.trim()) setInput(query);
  }
  const box = useRef<HTMLInputElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const search = useInfiniteQuery({
    queryKey: ["lab", "openings", query], enabled: !!query, initialPageParam: 0, retry: false,
    queryFn: async ({ signal, pageParam }) => (await api.get<Page>("/engine/openings", {
      params: { q: query, offset: pageParam }, signal,
    })).data,
    getNextPageParam: (last, _pages, offset) => offset + last.items.length < last.total ? offset + last.items.length : undefined,
  });
  useEffect(() => {
    if (input.trim() === query) return;
    const timer = setTimeout(() => replaceSearch(input.trim()), 200);
    return () => clearTimeout(timer);
  }, [input, query]);
  const waiting = input.trim() !== query || (!!query && search.isPending);
  const title = ko ? "오프닝 검색" : "Opening search";
  return <section className={styles.search} aria-label={title}>
    <h1>{title}</h1>
    <form role="search" onSubmit={event => {
      event.preventDefault();
      if (input.trim() !== query) replaceSearch(input.trim());
      else if (!waiting) {
        const href = results.current?.querySelector("a")?.getAttribute("href");
        if (href) router.push(href);
      }
    }}>
      <input ref={box} type="text" autoComplete="off" value={input} maxLength={200} aria-label={title}
        placeholder={ko ? "오프닝 이름, 라인, 수순…" : "Opening, line, moves…"}
        onChange={event => setInput(event.target.value)} onKeyDown={event => {
          if (event.key === "Escape") setInput("");
          if (event.key === "ArrowDown") {
            event.preventDefault();
            results.current?.querySelector("a")?.focus();
          }
        }} />
      <button type="button" aria-label={input ? (ko ? "지우기" : "Clear") : title} onClick={() => { setInput(""); box.current?.focus(); }}>
        <Glyph name={input ? "close" : "search"} />
      </button>
    </form>
    <div key={query} ref={results} className={styles.results} aria-live="polite" aria-busy={waiting}>
      {waiting ? <p>{ko ? "검색 중…" : "Searching…"}</p> : !query ? featured.map(row => (
        <Link key={row.name} href={row.href} prefetch={false}><span>{row.name}</span><b>{row.move}</b></Link>
      )) : <>
        {search.data?.pages.map(page => page.items.map(row => <Link key={`${row.eco}:${row.name}:${row.pgn}`}
          href={analysisHref(row)} prefetch={false} title={row.pgn}>
          <span>{row.name}<small>{row.pgn}</small></span><b>{row.eco}</b>
        </Link>))}
        {search.data?.pages[0].total === 0 && <p>{ko ? "일치하는 오프닝이 없습니다." : "No matching openings."}</p>}
        {search.isError ? <button onClick={() => search.isFetchNextPageError ? search.fetchNextPage() : search.refetch()}>
          {ko ? "검색 실패 · 다시 시도" : "Search failed · Retry"}
        </button> : search.hasNextPage && <button disabled={search.isFetchingNextPage} onClick={() => search.fetchNextPage()}>
          {ko ? "더 보기" : "More openings"}
        </button>}
      </>}
    </div>
  </section>;
}

function OpeningCard({ root, rows, previews }: OpeningCardData) {
  const [preview, setPreview] = useState<(typeof previews)[number]>();
  return <article className={styles.card}>
    <div className={styles.summary}>
      <div className={styles.diagram}>
        <PositionThumbnail fen={(preview || root).fen} />
        {!preview && previews.map(entry => <button key={entry.square} title={entry.move} aria-label={entry.move}
          style={{ left: `${(entry.square.charCodeAt(0) - 97) * 12.5}%`, top: `${(8 - Number(entry.square[1])) * 12.5}%` }}
          onClick={() => setPreview(entry)} />)}
        {preview && <button aria-label={root.name} className={styles.reset} onClick={() => setPreview(undefined)} />}
      </div>
      <Link href={(preview || root).href} prefetch={false}>
        <h2>{root.name}</h2>
        <p aria-live="polite">{preview ? preview.move : root.pgn}</p>
      </Link>
    </div>
    {rows.map(row => <Link className={styles.row} key={row.move} href={row.href} prefetch={false}>
      <strong>{row.move}</strong><span>{row.name}</span>
    </Link>)}
  </article>;
}

export default function Openings() {
  const ko = useSettings().language === "ko";
  return <div className={styles.grid}>
    <Search ko={ko} />
    {openingCards(ko).map(card => <OpeningCard key={card.root.name} {...card} />)}
  </div>;
}
