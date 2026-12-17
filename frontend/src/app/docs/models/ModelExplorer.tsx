"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import type { UseQueryResult } from "@tanstack/react-query";
import { ArrowUpRight, ChevronRight, Search, X } from "lucide-react";
import ModelIcon, { modelMaker } from "@/shared/components/arena/ModelIcon";
import { useArenaLeague, useArenaModels } from "@/features/arena/data/queries";
import { modelName, modelReason } from "@/features/arena/data/format";
import type { ArenaModel, League, ReasoningEffort } from "@/features/arena/data/types";
import Document, { Section } from "../Document";
import { DocsArenaLink } from "../DocsShell";
import { docs } from "../navigation";
import styles from "../docs.module.css";

const [rosterSection, runtimeSection] = docs["/models"].sections;
const efforts: Record<ReasoningEffort, string> = { low: "낮음", medium: "중간", high: "높음" };
type RuntimeQuery = UseQueryResult<{ models: ArenaModel[] }>;
type Entrant = { id: string; name: string; company: string; slug: string; effort?: ReasoningEffort };

/** The league decides who is listed; the registry only adds profile details. Results stay on the league page. */
function entrants(league: League, registered: ArenaModel[] = []): Entrant[] {
  return league.standings.map(({ model: id }) => {
    const profile = registered.find(model => model.id === id);
    return {
      id,
      name: profile && profile.display_name !== id ? profile.display_name : modelName(id),
      company: modelMaker(id).company ?? profile?.company ?? "",
      slug: modelName(id).toLowerCase().replace(/[^a-z0-9]+/g, "-"),
      effort: profile?.reasoning_effort,
    };
  }).sort((a, b) => a.name.localeCompare(b.name));
}

function RuntimeList({ models }: { models: ArenaModel[] }) {
  return <ul className={styles.runtimeList}>
    {models.map(model => <li key={model.id}>
      <div>
        <strong>{model.display_name}</strong>
        <small>{model.provider} · {model.api_model_id}</small>
        {model.description && <p>{model.description}</p>}
      </div>
      <span className={styles.availability} data-enabled={model.enabled}>
        {model.enabled ? "대국에 사용 가능" : modelReason(model.reason)}
      </span>
    </li>)}
  </ul>;
}

function RuntimeStatus({ query, id }: { query: RuntimeQuery; id?: string }) {
  const { data, isPending, isError, isFetching, refetch } = query;
  const models = id ? data?.models.filter(model => model.id === id) : data?.models;
  return <>
    {isPending && <p className={styles.state} role="status">대국 연동 정보를 불러오는 중입니다.</p>}
    {isError && <p className={styles.state}>
      <span role="alert">{data ? "마지막으로 확인한 연동 상태입니다." : "대국 연동 정보를 불러오지 못했습니다."}</span>{" "}
      <button className={styles.inlineButton} type="button" disabled={isFetching} onClick={() => void refetch()}>다시 시도</button>
    </p>}
    {models && (models.length ? <RuntimeList models={models} /> : <p className={styles.state}>{id ? "현재 서버에 등록되어 있지 않습니다." : "등록된 대국 실행 모델이 없습니다."}</p>)}
  </>;
}

function ModelProfile({ entrant, query, onClose }: { entrant: Entrant; query: RuntimeQuery; onClose: () => void }) {
  const panel = useRef<HTMLDialogElement>(null);
  const { id, name, company, effort } = entrant;
  const { source } = modelMaker(id);

  useLayoutEffect(() => {
    panel.current?.showModal();
  }, []);

  return <dialog ref={panel} className={styles.detailPanel} aria-labelledby="model-profile-name" onClose={onClose} onClick={event => {
    if (event.target === event.currentTarget) panel.current?.close();
  }}>
    <div className={styles.panelLayout}>
      <header className={styles.panelHeader}>
        <span>모델 프로필</span>
        <button className={styles.iconButton} type="button" aria-label="상세 정보 닫기" onClick={() => panel.current?.close()}><X size={21} aria-hidden="true" /></button>
      </header>
      <div className={styles.panelContent}>
        <div className={styles.profileHeading}>
          <ModelIcon model={id} size={48} />
          <div><small>{company}</small><h2 id="model-profile-name">{name}</h2></div>
        </div>
        {effort && <section className={styles.profileSection}>
          <h3>추론 수준</h3>
          <p>{efforts[effort]}</p>
        </section>}
        <section className={styles.profileSection}>
          <h3>대국 연동</h3>
          <RuntimeStatus query={query} id={id} />
        </section>
        {source && <p className={styles.profileSection}><a className={styles.textLink} href={source} target="_blank" rel="noreferrer">공식 로고 출처 <ArrowUpRight size={15} aria-hidden="true" /></a></p>}
      </div>
    </div>
  </dialog>;
}

export default function ModelExplorer() {
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const models = useArenaModels();
  const { data: league, isPending, isError, isFetching, refetch } = useArenaLeague("latest", 15_000);
  const roster = league ? entrants(league, models.data?.models) : [];
  const modelParam = useSearchParams().get("model");
  const selected = roster.find(({ id, slug }) => id === modelParam || slug === modelParam);
  const normalized = query.trim().toLowerCase();
  const visible = normalized ? roster.filter(({ id, name, company }) => `${id} ${name} ${company}`.toLowerCase().includes(normalized)) : roster;

  return <Document page="/models">
    <Section section={rosterSection}>
      {isPending && <p className={styles.state} role="status">리그 참가 명단을 불러오는 중입니다.</p>}
      {isError && <p className={styles.state}>
        <span role="alert">{league ? "마지막으로 확인한 리그 명단입니다." : "리그 참가 명단을 불러오지 못했습니다."}</span>{" "}
        <button className={styles.inlineButton} type="button" disabled={isFetching} onClick={() => void refetch()}>다시 시도</button>
      </p>}
      {league === null && <p className={styles.state}>아직 시작한 리그가 없습니다.</p>}
      {league && <>
      <p>최신 <DocsArenaLink path="/league">리그</DocsArenaLink>에 참가한 {roster.length}개 모델입니다. 순위와 전적은 리그에서 볼 수 있습니다. 모델을 선택하면 추론 수준과 대국 연동 상태가 나옵니다.</p>
      <label className={styles.modelSearch}>
        <Search size={17} aria-hidden="true" /><span className="sr-only">모델 또는 개발사 검색</span>
        <input ref={input} type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="모델 또는 개발사 검색" />
        {normalized && <small role="status">{visible.length}개</small>}
      </label>
      {visible.length ? <ul className={styles.modelList}>
        {visible.map(entrant => <li key={entrant.id}>
          <a href={`?model=${encodeURIComponent(entrant.id)}`} aria-haspopup="dialog" onClick={event => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
            event.preventDefault();
            const url = new URL(window.location.href);
            url.searchParams.set("model", entrant.id);
            window.history.replaceState(null, "", url);
          }}>
            <ModelIcon model={entrant.id} size={32} />
            <span><strong>{entrant.name}</strong><small>{[entrant.company, entrant.effort && `추론 ${efforts[entrant.effort]}`].filter(Boolean).join(" · ")}</small></span>
            <ChevronRight size={16} aria-hidden="true" />
          </a>
        </li>)}
      </ul> : <p className={styles.state}>일치하는 모델이 없습니다.{" "}
        <button className={styles.inlineButton} type="button" onClick={() => {
          setQuery("");
          input.current?.focus();
        }}>검색어 지우기</button>
      </p>}
      </>}
    </Section>
    <Section section={runtimeSection}>
      <p>서버에 등록된 모든 모델입니다. 리그에 참가하지 않은 모델도 포함합니다.</p>
      <RuntimeStatus query={models} />
    </Section>
    {selected && <ModelProfile key={selected.id} entrant={selected} query={models} onClose={() => {
      const url = new URL(window.location.href);
      url.searchParams.delete("model");
      window.history.replaceState(null, "", url);
    }} />}
  </Document>;
}
