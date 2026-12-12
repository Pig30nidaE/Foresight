"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelBrands } from "@/shared/components/arena/model-brands";
import { finalRoster, type RosterModel } from "@/features/arena/data/final-roster";
import { useArenaModels } from "@/features/arena/data/queries";
import { modelReason } from "@/features/arena/data/format";
import styles from "../docs.module.css";

const roster = finalRoster.map((model, index) => ({ model, number: index + 1 }));

function analysisLabel(model: RosterModel) {
  return model.reasoning === "해설" ? "공개 해설 · 예상 수순" : `추론 제공 · ${model.reasoning}`;
}

function ModelCard({ model, number, onSelect }: { model: RosterModel; number: number; onSelect: () => void }) {
  return <button type="button" className={styles.modelCard} onClick={onSelect} aria-label={`${model.name} 상세 정보`}>
    <span className={styles.cardTop}><span className={styles.rosterNumber}>#{number}</span><span>{modelBrands[model.brand].company}</span></span>
    <span className={styles.iconBox}><ModelIcon model={model.name} brand={model.brand} size={44} /></span>
    <span className={styles.cardName}><strong>{model.name}</strong><small>{analysisLabel(model)}</small></span>
  </button>;
}

function ModelRuntimeInfo({ endpoints }: { endpoints: NonNullable<RosterModel["endpoints"]> }) {
  const { data, isPending, isError } = useArenaModels();
  if (isPending) return <p role="status">대국 연동 정보를 불러오는 중입니다.</p>;
  if (isError && !data) return <p role="alert">대국 연동 정보를 불러오지 못했습니다.</p>;
  const models = data?.models.filter(model => endpoints.includes(`${model.provider}:${model.api_model_id}`));
  if (!models?.length) return <p>현재 연결된 대국 실행 모델이 없습니다.</p>;
  return <ul className={styles.runtimeList}>
    {models.map(model => <li key={model.id}>
      <strong>{model.id}</strong>
      <span>{model.provider} · {model.api_model_id}</span>
      <span className={styles.availability} data-enabled={model.enabled}>{model.enabled ? "대국 설정에서 선택 가능" : modelReason(model.reason)}</span>
    </li>)}
  </ul>;
}

function ModelProfile({ model, onClose }: { model: RosterModel; onClose: () => void }) {
  const panel = useRef<HTMLDialogElement>(null);
  const { company, source } = modelBrands[model.brand];

  useLayoutEffect(() => {
    const dialog = panel.current;
    dialog?.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  }, []);

  return <dialog ref={panel} className={styles.detailPanel} aria-labelledby="model-profile-name" onClose={onClose} onClick={event => {
    if (event.target === event.currentTarget) panel.current?.close();
  }}>
    <div className={styles.panelLayout}>
      <header className={styles.panelHeader}><span>MODEL PROFILE</span><button type="button" aria-label="상세 정보 닫기" onClick={() => panel.current?.close()}><X size={20} aria-hidden="true" /></button></header>
      <div className={styles.panelContent}>
        <div className={styles.profileHeading}>
          <span className={styles.profileIcon}><ModelIcon model={model.name} brand={model.brand} size={44} /></span>
          <div><span className={styles.profileCompany}>{company}</span><h2 id="model-profile-name">{model.name}</h2></div>
        </div>
        <section className={styles.profileSection}>
          <h3>{analysisLabel(model)}</h3>
          <p>{model.reasoning === "해설" ? "추론 요약 대신 모델이 착수와 함께 보낸 체스 해설과 합법적인 예상 수순을 표시합니다."
            : "참가 모델 명단의 제공 형식입니다. Live에서는 제공자가 공개한 텍스트만 표시합니다."}</p>
        </section>
        <section className={styles.profileSection}>
          <h3>대국 연동</h3>
          {model.endpoints ? <ModelRuntimeInfo endpoints={model.endpoints} /> : <p>현재 연결된 대국 실행 모델이 없습니다.</p>}
        </section>
        {source && <a className={styles.textLink} href={source} target="_blank" rel="noreferrer">공식 로고 출처</a>}
      </div>
    </div>
  </dialog>;
}

export default function ModelExplorer() {
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<RosterModel | null>(null);
  const normalized = query.trim().toLowerCase();
  const visible = normalized ? roster.filter(({ model }) =>
    `${model.name} ${modelBrands[model.brand].company}`.toLowerCase().includes(normalized)) : roster;

  return <div className={styles.document}>
    <header className={styles.pageHeader} id="roster">
      <div><p className={styles.kicker}>AI CHESS ROSTER</p><h1>참가 모델</h1><p className={styles.description}>Arena 최종 참가 모델 {roster.length}종. 서버의 테스트용 모델 등록과는 별도입니다.</p></div>
      <label className={styles.search}><Search size={18} aria-hidden="true" /><span className="sr-only">모델 검색</span><input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="모델 또는 개발사 검색" />{normalized && <span className={styles.searchCount} aria-live="polite">{visible.length}개</span>}</label>
    </header>
    {visible.length ? <ol className={styles.modelGrid} aria-label="최종 참가 모델">
      {visible.map(({ model, number }) => <li key={model.name}><ModelCard model={model} number={number} onSelect={() => setSelected(model)} /></li>)}
    </ol> : <div className={styles.empty}><p>검색 결과가 없습니다.</p><button type="button" onClick={() => setQuery("")}>검색어 지우기</button></div>}
    {selected && <ModelProfile model={selected} onClose={() => setSelected(null)} />}
  </div>;
}
