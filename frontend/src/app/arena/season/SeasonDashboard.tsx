import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { DEFAULT_POSITION } from "chess.js";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { cancelSeason } from "@/features/arena/data/api";
import type { Season, SeasonMatch } from "@/features/arena/data/types";
import ModelIcon from "@/shared/components/arena/ModelIcon";
import { usePrefersReducedMotion } from "@/shared/hooks/usePrefersReducedMotion";
import { ArenaLink, useArenaHref } from "../ArenaShell";
import MatchBoard from "../MatchBoard";
import { engineEvaluation } from "../evaluation";
import styles from "./season.module.css";

function resultLabel(match: SeasonMatch) {
  switch (match.status) {
    case "queued": return "대기";
    case "running": return "관전";
    case "interrupted": return match.reason === "operator_cancelled" ? "취소" : "중단";
    case "limit": return "호출 한도";
    case "completed": return match.result === "1/2-1/2" ? "½–½" : match.result;
  }
}

function Player({ name, color }: { name: string; color?: "white" | "black" }) {
  return <span className={styles.name} title={name}>{color && <i data-color={color} aria-label={color === "white" ? "백" : "흑"} />}<ModelIcon model={name} size={18} /><span>{name}</span></span>;
}

function BoardScore({ match }: { match: SeasonMatch }) {
  const score = match.evaluation;
  if (!match.fen || score?.stage === "opening") return <span>오프닝</span>;
  if (!score) return <span>분석 중</span>;
  if (score.stage === "error") return <span>분석 불가</span>;
  const { text, share, description } = engineEvaluation(score);
  const label = `${description} · ${score.stage === "preview" ? "예비" : "최종"}`;
  return <span className={styles.score} role="img" title={label} aria-label={label}>
    <span className={styles.track}><span style={{ width: `${share}%` }} /></span>
    {score.stage === "preview" ? `≈${text}` : text}
  </span>;
}

function Standings({ rows }: { rows: Season["standings"] }) {
  const ranked = rows.some(row => row.played > 0);
  return <section className={styles.standings}>
    <h2>시즌 순위 <span>{rows.length}팀</span></h2>
    <table aria-label="시즌 순위">
      <thead><tr><th scope="col">순위</th><th scope="col">팀 (모델)</th><th scope="col">승</th><th scope="col">무</th><th scope="col">패</th><th scope="col">승점</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.model}>
        <td>{ranked ? rows.findIndex(other => other.points === row.points) + 1 : "–"}</td><th scope="row">
          <Player name={row.model} />
          {row.reasoning_effort && <small>추론 {row.reasoning_effort}</small>}
        </th>
        <td>{row.wins}</td><td>{row.draws}</td><td>{row.losses}</td><td>{row.points}</td>
      </tr>)}</tbody>
    </table>
    <p className={styles.note}>승 3점, 무승부 1점, 패 0점입니다. 중단되거나 호출 한도로 끝난 판은 순위에 반영하지 않습니다.</p>
  </section>;
}

export default function SeasonDashboard({ season, canControl }: { season: Season; canControl: boolean }) {
  const href = useArenaHref();
  const client = useQueryClient();
  const reducedMotion = usePrefersReducedMotion();
  const [round, setRound] = useState<number | null>(null);
  const { matches } = season;
  const live = matches.filter(m => m.status === "running");
  const queued = matches.filter(m => m.status === "queued");
  const finished = matches.length - live.length - queued.length;
  const active = finished < matches.length;
  const rounds = matches[matches.length - 1].round;
  const current = live[0]?.round ?? queued[0]?.round ?? rounds;
  const latest = live.at(-1)?.round ?? current;
  const roundLabel = current === latest ? current : `${current}~${latest}`;
  const viewed = round ?? current;
  const fixtures = matches.filter(m => m.round === viewed);
  const stop = useMutation({
    mutationFn: () => cancelSeason(season.id),
    retry: false,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["arena", "season", season.id] });
      void client.invalidateQueries({ queryKey: ["arena", "seasons"] });
    },
  });
  return <>
    <section className={styles.overview}>
      <div className={styles.row}>
        <h2>{season.name}</h2>
        {canControl && active && <button className={styles.stop} type="button" disabled={stop.isPending || stop.isSuccess} onClick={() => {
          if (window.confirm(`진행 중인 ${live.length}판과 대기 중인 ${queued.length}판을 모두 중단할까요? 종료된 결과는 유지되며 이미 전송한 요청은 과금될 수 있습니다.`)) stop.mutate();
        }}>시즌 중단</button>}
      </div>
      <p className={styles.note}>{season.standings.length}개 모델 · {season.legs === 2 ? "백·흑 교대 2판" : "단판 리그"} · {season.benchmark === "timed" ? "시간제" : "무시계"} · 한 판당 최대 {season.max_calls}회 호출 · {season.engine ? "Stockfish 분석 · 백 기준" : "엔진 분석 없음"}</p>
      <div className={styles.row}><strong>{active ? `${roundLabel} / ${rounds} 라운드` : "시즌 종료"}</strong><span>종료 {finished} / {matches.length}판</span></div>
      <progress aria-label="시즌 종료 대국 수" max={matches.length} value={finished} />
      {stop.isError && <p role="alert">시즌을 중단하지 못했습니다. 실행 권한과 현재 진행 상태를 확인하세요.</p>}
    </section>
    <div className={styles.layout}>
      <div className={styles.play}>
        {active && <section>
          <div className={styles.row}><h2>동시 대국 <span>{live.length} / {season.concurrency}</span></h2><span>대기 {queued.length}판</span></div>
          {live.length ? <div className={styles.boards}>{live.map(match => <ArenaLink className={styles.boardLink} key={match.id} prefetch={false} href={href(`/live?match=${match.id}`)}>
            <div className={styles.boardInfo}>
              <span className={styles.hint}>{match.round}라운드</span>
              {season.engine && <BoardScore match={match} />}
            </div>
            <Player name={match.black} color="black" />
            <div className={styles.board} aria-label={`${match.white} 대 ${match.black} 관전`}>
              <MatchBoard id={`season-${match.id}`} fen={match.fen ?? DEFAULT_POSITION} lastMove={match.last_move ?? undefined} live reducedMotion={reducedMotion} />
            </div>
            <Player name={match.white} color="white" />
          </ArenaLink>)}</div> : <p className={styles.waiting}>대국 시작 대기 중입니다. 워커에 빈자리가 나면 자동으로 시작됩니다.</p>}
        </section>}
        <section>
          <div className={styles.row}>
            <h2>대진표</h2>
            <div className={styles.round}>
              {active && round !== null && <button onClick={() => setRound(null)}>현재로</button>}
              <button aria-label="이전 라운드" disabled={viewed <= 1} onClick={() => setRound(viewed - 1)}><ChevronLeft size={18} /></button>
              <select aria-label="라운드 선택" value={viewed} onChange={e => setRound(Number(e.target.value))}>
                {Array.from({ length: rounds }, (_, i) => <option key={i} value={i + 1}>{i + 1}라운드</option>)}
              </select>
              <button aria-label="다음 라운드" disabled={viewed >= rounds} onClick={() => setRound(viewed + 1)}><ChevronRight size={18} /></button>
            </div>
          </div>
          <div className={styles.fixtures}>
            {fixtures.map(match => <ArenaLink key={match.id} className={styles.fixture} prefetch={false} href={href(`/live?match=${match.id}`)}>
              <Player color="white" name={match.white} />
              <strong data-status={match.status}>{resultLabel(match)}</strong>
              <Player color="black" name={match.black} />
              <small title={match.opening.name}>{match.opening.eco} · {match.opening.name}</small>
              <ChevronRight size={16} />
            </ArenaLink>)}
          </div>
        </section>
      </div>
      <Standings rows={season.standings} />
    </div>
  </>;
}
