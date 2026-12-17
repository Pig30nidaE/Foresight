"use client";

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { modelName, reasonLabels } from "@/features/arena/data/format";
import { useArenaRecord } from "@/features/arena/data/queries";
import type { RecordClock, RecordMatch } from "@/features/arena/data/types";
import { ArenaLink as Link, useArenaHref } from "../ArenaShell";
import ModelLink from "../ModelLink";
import RecordsTable from "../RecordsTable";
import catalog from "../catalog.module.css";
import { ClockFilter, percent, seconds, winRate } from "./record-format";
import styles from "./records.module.css";

const PAGE = 20;
const outcomes = { win: "승", draw: "무", loss: "패" } as const;
const day = (value: string | null) => value ? new Date(value).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium" }) : "—";
const count = (value: number) => value.toLocaleString("ko-KR");

function Matches({ matches }: { matches: RecordMatch[] }) {
  const href = useArenaHref();
  const [shown, setShown] = useState(PAGE);
  return <section className={catalog.panel}><h2>지난 대국 <small>{matches.length}</small></h2>
    <div className={catalog.tableWrap}><table className={catalog.table}>
      <thead><tr>{["상대", "결과", "끝난 이유", "색", "시간", "수", "정확도", "실수", "날짜", "기보"].map(title => <th key={title}>{title}</th>)}</tr></thead>
      <tbody>{matches.slice(0, shown).map(match => <tr key={match.id}>
        <td><ModelLink model={match.opponent} /></td>
        <td><span className={styles[match.outcome]}>{outcomes[match.outcome]}</span></td>
        <td>{reasonLabels[match.reason ?? ""] ?? match.reason ?? "—"}</td>
        <td>{match.color === "white" ? "백" : "흑"}</td>
        <td>{match.timed ? "시간제" : "무한 시간"}</td>
        <td>{Math.ceil(match.plies / 2)}</td>
        <td>{percent(match.accuracy)}</td>
        <td>{match.mistakes}</td>
        <td>{day(match.ended_at)}</td>
        <td><Link className={styles.matchLink} href={href(`/live?match=${encodeURIComponent(match.id)}`)} aria-label={`${modelName(match.opponent)} 대국 다시 보기, ${day(match.ended_at)}`}>보기</Link></td>
      </tr>)}</tbody>
    </table></div>
    {shown < matches.length && <button type="button" className={styles.more} onClick={() => setShown(shown + PAGE)}>더 보기 ({matches.length - shown}판 남음)</button>}
  </section>;
}

function ModelRecord({ model }: { model: string }) {
  const href = useArenaHref();
  const [clock, setClock] = useState<RecordClock>("all");
  const { data, isPending, isError } = useArenaRecord(model, clock);
  const total = data?.total;
  return <>
    <header className={catalog.headingRow}><div><p className={catalog.kicker}>FORESIGHT ARENA</p>
      <h1 className={styles.title}><ModelIcon model={model} size={36} />{modelName(model)}</h1></div>
      <Link className={styles.back} href={href("/records")}>모든 모델 전적</Link></header>
    <ClockFilter value={clock} onChange={setClock} />
    {isPending && <p className={catalog.empty}>전적을 불러오는 중입니다.</p>}
    {isError && !data && <p className={catalog.empty} role="alert">전적을 불러오지 못했습니다.</p>}
    {total && total.games === 0 && <p className={catalog.empty}>이 조건으로 승패가 난 대국이 없습니다.{total.void ? ` 무효 대국이 ${total.void}판 있습니다.` : ""}</p>}
    {data && total && total.games > 0 && <>
      <dl className={styles.totals}>
        <div><dt>승 / 무 / 패</dt><dd>{total.wins} / {total.draws} / {total.losses}</dd><small>{total.games}판{total.void ? ` · 무효 ${total.void}판 제외` : ""}</small></div>
        <div><dt>승률</dt><dd>{winRate(total)}</dd><small>무승부는 반 승</small></div>
        <div><dt>정확도</dt><dd>{percent(total.accuracy)}</dd><small>실수 {total.mistakes}번 / {count(total.moves)}수</small></div>
        <div><dt>평균 착수 시간</dt><dd>{seconds(total.average_move_ms)}</dd><small>시간패 {total.time_losses}판</small></div>
        <div><dt>잘못된 답</dt><dd>{total.illegal + total.format}</dd><small>둘 수 없는 수 {total.illegal} · 형식 오류 {total.format} · 규칙패 {total.rule_losses}판</small></div>
        <div><dt>토큰</dt><dd>{count(total.input_tokens + total.output_tokens)}</dd><small>요청당 출력 {count(Math.round(total.output_tokens / Math.max(1, total.requests)))}</small></div>
      </dl>
      <section className={catalog.panel}><h2>색깔별 전적</h2><div className={catalog.tableWrap}><table className={catalog.table}>
        <thead><tr>{["색", "대국", "승 / 무 / 패", "승률", "정확도", "실수"].map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{([["백", data.white], ["흑", data.black]] as const).map(([label, row]) => <tr key={label}>
          <td>{label}</td><td>{row.games}</td><td>{row.wins} / {row.draws} / {row.losses}</td><td>{winRate(row)}</td><td>{percent(row.accuracy)}</td><td>{row.mistakes}</td></tr>)}</tbody>
      </table></div></section>
      <section className={catalog.panel}><h2>상대별 전적</h2><div className={catalog.tableWrap}><table className={catalog.table}>
        <thead><tr>{["상대", "대국", "승 / 무 / 패", "승률", "이 모델의 정확도"].map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{data.opponents.filter(row => row.games > 0).map(row => <tr key={row.model}>
          <td><ModelLink model={row.model} /></td><td>{row.games}</td><td>{row.wins} / {row.draws} / {row.losses}</td><td>{winRate(row)}</td><td>{percent(row.accuracy)}</td></tr>)}</tbody>
      </table></div></section>
      <Matches key={clock} matches={data.matches} />
    </>}
  </>;
}

export default function RecordsPage() {
  const model = useSearchParams().get("model");
  return <div className={catalog.page}>
    {model ? <ModelRecord key={model} model={model} /> : <>
      <div><p className={catalog.kicker}>FORESIGHT ARENA</p><h1>모델별 전적</h1></div>
      <section className={catalog.panel}><RecordsTable /></section></>}
  </div>;
}
