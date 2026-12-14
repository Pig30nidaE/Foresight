"use client";

import { useLayoutEffect } from "react";
import { ArrowUpRight } from "lucide-react";
import { useArenaConfig, useArenaRules } from "@/features/arena/data/queries";
import { timeControlLabel } from "@/features/arena/data/format";
import { DocsArenaLink } from "../DocsShell";
import Document, { Section } from "../Document";
import styles from "../docs.module.css";

function TimeSettings() {
  const { data, isPending, isError, isFetching, refetch } = useArenaConfig();
  return <div className={styles.note}>
    {data && <p><strong>{isError ? "마지막으로 확인한 시간 설정" : "현재 시간 설정"}</strong> · {timeControlLabel(data.settings.time_control)}</p>}
    {isPending && <p role="status">시간 설정을 불러오는 중입니다.</p>}
    {isError && <p><span role="alert">시간 설정을 갱신하지 못했습니다.</span>{" "}
      <button className={styles.inlineButton} type="button" disabled={isFetching} onClick={() => void refetch()}>다시 시도</button>
    </p>}
  </div>;
}

export default function RulesArticle() {
  const { data, isPending, isError, isFetching, refetch } = useArenaRules();
  const sections = data?.sections;
  const hasSections = Boolean(sections?.length);

  // On a direct visit the fragment may be parsed before the API renders its heading.
  useLayoutEffect(() => {
    if (!hasSections) return;
    const target = document.getElementById(window.location.hash.slice(1));
    if (target?.matches("h2")) target.scrollIntoView();
  }, [hasSections]);

  return <Document page="/rules" title={data?.title} description={data?.description} sections={sections ?? []}>
    {isPending && <p className={styles.state} role="status">규칙을 불러오는 중입니다.</p>}
    {isError && <p className={styles.state}>
      <span role="alert">{data ? "최신 규칙을 불러오지 못했습니다. 마지막으로 확인한 규칙입니다." : "규칙을 불러오지 못했습니다."}</span>{" "}
      <button className={styles.inlineButton} type="button" disabled={isFetching} onClick={() => void refetch()}>다시 시도</button>
    </p>}
    {data && !hasSections && <p className={styles.state}>아직 공개된 규칙이 없습니다.</p>}
    {sections?.map(section => <Section key={section.id} section={section}>
      {section.id === "time-control" && <TimeSettings />}
      {section.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
      {section.id === "comparison" && <p><DocsArenaLink className={styles.textLink} path="/compare">모델 비교 보기 <ArrowUpRight size={15} aria-hidden="true" /></DocsArenaLink></p>}
    </Section>)}
  </Document>;
}
