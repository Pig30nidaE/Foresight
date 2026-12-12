"use client";

import { ArrowUpRight } from "lucide-react";
import { useArenaConfig, useArenaRules } from "@/features/arena/data/queries";
import { timeControlLabel } from "@/features/arena/data/format";
import { useDocsArenaBase } from "../DocsShell";
import styles from "../docs.module.css";

export default function RulesArticle() {
  const arenaBase = useDocsArenaBase();
  const rules = useArenaRules();
  const config = useArenaConfig();
  return <article className={`${styles.document} ${styles.rulesArticle}`}>
    {rules.isPending && <p className={styles.empty} role="status">규칙을 불러오는 중입니다.</p>}
    {rules.isError && !rules.data && <div className={styles.empty} role="alert"><p>규칙을 불러오지 못했습니다.</p><button type="button" onClick={() => void rules.refetch()}>다시 시도</button></div>}
    {rules.data && <>
      <header className={styles.pageHeader}><div><p className={styles.kicker}>ARENA · RULES</p><h1>{rules.data.title}</h1><p className={styles.description}>{rules.data.description}</p></div></header>
      {rules.data.sections.map((section, index) => <section key={section.id} id={section.id} className={styles.ruleSection}>
        <h2><span>{String(index + 1).padStart(2, "0")}</span>{section.title}</h2>
        {section.id === "time-control" && <div className={styles.callout}>{config.data ? <><strong>현재 시간 설정</strong><p>{timeControlLabel(config.data.settings.time_control)}</p></> : <p>{config.isError ? "현재 시간 설정을 불러오지 못했습니다." : "현재 시간 설정을 불러오는 중입니다."}</p>}</div>}
        {section.paragraphs.map((paragraph, paragraphIndex) => <p key={paragraphIndex}>{paragraph}</p>)}
        {section.id === "comparison" && <a className={styles.textLink} href={`${arenaBase}/compare`}>모델 비교 보기 <ArrowUpRight size={15} aria-hidden="true" /></a>}
      </section>)}
    </>}
  </article>;
}
