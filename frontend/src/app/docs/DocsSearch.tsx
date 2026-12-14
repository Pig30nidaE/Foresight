"use client";

import Link from "next/link";
import { ArrowUpRight, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useArenaRules } from "@/features/arena/data/queries";
import { docGroups, docHref, docs } from "./navigation";
import styles from "./docs.module.css";

function normalize(value: string) {
  return value.normalize("NFKC").toLowerCase();
}

export default function DocsSearch({ base, close }: { base: string; close: () => void }) {
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const first = useRef<HTMLAnchorElement>(null);
  const { data: liveRules } = useArenaRules();
  const words = normalize(query).trim().split(/\s+/).filter(Boolean);
  const results: { title: string; parent?: string; href: string }[] = [];

  for (const { pages } of docGroups) {
    for (const page of pages) {
      const doc = docs[page];
      const title = page === "/rules" ? liveRules?.title ?? doc.title : doc.title;
      const docMatch = normalize(`${title} ${doc.title} ${doc.description} ${doc.terms ?? ""}`);
      if (words.every(word => docMatch.includes(word))) results.push({ title, href: docHref(base, page) });
      if (!words.length) continue;
      const sections = page === "/rules" ? liveRules?.sections ?? doc.sections : doc.sections;
      for (const section of sections) {
        const fallback = doc.sections.find(item => item.id === section.id);
        const match = normalize(`${section.title} ${fallback?.title ?? ""} ${fallback?.terms ?? ""}`);
        if (words.every(word => match.includes(word) || docMatch.includes(word)) && words.some(word => match.includes(word))) {
          results.push({ title: section.title, parent: title, href: docHref(base, page, section.id) });
        }
      }
    }
  }

  useEffect(() => { input.current?.focus(); }, []);

  return <>
    <form className={styles.searchForm} role="search" onSubmit={event => {
      event.preventDefault();
      first.current?.click();
    }}>
      <Search size={20} aria-hidden="true" />
      <label htmlFor="docs-search-input" className="sr-only">문서와 섹션 검색</label>
      <input ref={input} id="docs-search-input" type="search" placeholder="문서와 섹션 검색…" autoComplete="off" value={query} onChange={event => setQuery(event.target.value)} />
      <button type="button" className={styles.iconButton} onClick={close} aria-label="검색 닫기"><X size={20} aria-hidden="true" /></button>
    </form>
    <p className={styles.searchSummary} role="status">{words.length ? `검색 결과 ${results.length}개` : "바로가기"}</p>
    {results.length ? <ul className={styles.searchResults}>
      {results.map(({ title, parent, href }, index) => <li key={href}>
        <Link ref={index === 0 ? first : undefined} href={href} prefetch={false} onNavigate={close}>
          <span>{title}{parent && <small>{parent}</small>}</span><ArrowUpRight size={15} aria-hidden="true" />
        </Link>
      </li>)}
    </ul> : <p className={styles.noResults}>다른 검색어를 입력해 보세요.</p>}
  </>;
}
