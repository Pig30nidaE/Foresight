"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import type { UseQueryResult } from "@tanstack/react-query";
import { ArrowUpRight, ChevronRight, Search, X } from "lucide-react";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelBrands } from "@/shared/components/arena/model-brands";
import { finalRoster, type RosterModel } from "@/features/arena/data/final-roster";
import { useArenaModels } from "@/features/arena/data/queries";
import { modelReason } from "@/features/arena/data/format";
import type { ArenaModel } from "@/features/arena/data/types";
import Document, { Section } from "../Document";
import { docs } from "../navigation";
import styles from "../docs.module.css";

const roster = finalRoster.map(model => ({
  model,
  slug: model.name.toLowerCase().replace(/[^a-z0-9]+/g, "-"),
  search: `${model.name} ${modelBrands[model.brand].company}`.toLowerCase(),
}));
const [rosterSection, runtimeSection] = docs["/models"].sections;
type RuntimeQuery = UseQueryResult<{ models: ArenaModel[] }>;

function analysisLabel(model: RosterModel) {
  return model.reasoning === "해설" ? "공개 해설 · 예상 수순" : `추론 ${model.reasoning}`;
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

function RuntimeStatus({ query, endpoints }: { query: RuntimeQuery; endpoints?: NonNullable<RosterModel["endpoints"]> }) {
  const { data, isPending, isError, isFetching, refetch } = query;
  const models = endpoints ? data?.models.filter(model => endpoints.includes(`${model.provider}:${model.api_model_id}`)) : data?.models;
  return <>
    {isPending && <p className={styles.state} role="status">대국 연동 정보를 불러오는 중입니다.</p>}
    {isError && <p className={styles.state}>
      <span role="alert">{data ? "마지막으로 확인한 연동 상태입니다." : "대국 연동 정보를 불러오지 못했습니다."}</span>{" "}
      <button className={styles.inlineButton} type="button" disabled={isFetching} onClick={() => void refetch()}>다시 시도</button>
    </p>}
    {models && (models.length ? <RuntimeList models={models} /> : <p className={styles.state}>{endpoints ? "연결된 대국 실행 모델이 없습니다." : "등록된 대국 실행 모델이 없습니다."}</p>)}
  </>;
}

function ModelProfile({ model, query, onClose }: { model: RosterModel; query: RuntimeQuery; onClose: () => void }) {
  const panel = useRef<HTMLDialogElement>(null);
  const { company, source } = modelBrands[model.brand];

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
          <ModelIcon model={model.name} brand={model.brand} size={48} />
          <div><small>{company}</small><h2 id="model-profile-name">{model.name}</h2></div>
        </div>
        <section className={styles.profileSection}>
          <h3>{analysisLabel(model)}</h3>
          <p>{model.reasoning === "해설" ? "모델이 착수와 함께 보낸 체스 해설과 확인된 예상 수순을 표시합니다."
            : "참가 명단의 제공 형식입니다. Live에는 제공자가 공개한 텍스트만 표시됩니다."}</p>
        </section>
        <section className={styles.profileSection}>
          <h3>대국 연동</h3>
          {model.endpoints ? <RuntimeStatus query={query} endpoints={model.endpoints} /> : <p>참가 명단에 있지만 연결된 대국 실행 모델은 없습니다.</p>}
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
  const modelParam = useSearchParams().get("model");
  const selected = roster.find(entry => entry.slug === modelParam);
  const normalized = query.trim().toLowerCase();
  const visible = normalized ? roster.filter(entry => entry.search.includes(normalized)) : roster;

  return <Document page="/models">
    <Section section={rosterSection}>
      <p>{roster.length}종의 참가 명단입니다. 모델을 선택하면 공개 분석 형식과 대국 연동 상태를 볼 수 있습니다.</p>
      <label className={styles.modelSearch}>
        <Search size={17} aria-hidden="true" /><span className="sr-only">모델 또는 개발사 검색</span>
        <input ref={input} type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="모델 또는 개발사 검색" />
        {normalized && <small role="status">{visible.length}개</small>}
      </label>
      {visible.length ? <ul className={styles.modelList}>
        {visible.map(({ model, slug }) => <li key={slug}>
          <a href={`?model=${slug}`} aria-haspopup="dialog" onClick={event => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
            event.preventDefault();
            const url = new URL(window.location.href);
            url.searchParams.set("model", slug);
            window.history.replaceState(null, "", url);
          }}>
            <ModelIcon model={model.name} brand={model.brand} size={32} />
            <span><strong>{model.name}</strong><small>{modelBrands[model.brand].company} · {analysisLabel(model)}</small></span>
            <ChevronRight size={16} aria-hidden="true" />
          </a>
        </li>)}
      </ul> : <p className={styles.state}>일치하는 모델이 없습니다.{" "}
        <button className={styles.inlineButton} type="button" onClick={() => {
          setQuery("");
          input.current?.focus();
        }}>검색어 지우기</button>
      </p>}
    </Section>
    <Section section={runtimeSection}>
      <p>서버 등록 목록입니다. 최종 참가 명단과 다를 수 있습니다.</p>
      <RuntimeStatus query={models} />
    </Section>
    {selected && <ModelProfile key={selected.slug} model={selected.model} query={models} onClose={() => {
      const url = new URL(window.location.href);
      url.searchParams.delete("model");
      window.history.replaceState(null, "", url);
    }} />}
  </Document>;
}
