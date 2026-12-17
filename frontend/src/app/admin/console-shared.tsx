import { useEffect, useId, useRef, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, ArrowUpRight, RefreshCw, X } from "lucide-react";
import { AdminApiError, arenaAdmin, errorMessage } from "@/features/arena/admin/client";
import { modelName } from "@/features/arena/data/format";
import type { ArenaModel, MatchSummary, Schedule } from "@/features/arena/data/types";
import styles from "./admin.module.css";

export const pageSize = 20;
export const modelsKey = ["arena-admin", "models"] as const;
export const matchKey = ["arena-admin", "matches"] as const;
export const scheduleKey = ["arena-admin", "schedules"] as const;
export const rulesKey = ["arena-admin", "rules"] as const;
export const matchFilters = {
  all: "전체", active: "진행·대기", running: "진행 중", queued: "대기 중", completed: "종료", interrupted: "중단", limit: "한도 도달",
};
export type MatchFilter = keyof typeof matchFilters;
export type ModelFilter = "all" | "enabled" | "blocked" | "inactive";
export const scheduleLabels: Record<Schedule["status"], string> = { draft: "초안", published: "공개", cancelled: "취소" };
export const dateFormat = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short" });

export function useModels() {
  return useQuery({ queryKey: modelsKey, queryFn: ({ signal }) => arenaAdmin.listModels(signal), retry: retryRead });
}
export function useProviders() {
  return useQuery({ queryKey: ["arena-admin", "providers"], queryFn: ({ signal }) => arenaAdmin.listProviders(signal), retry: retryRead });
}
export function useMatches(status: MatchFilter, offset = 0, limit = pageSize) {
  return useQuery({ queryKey: [...matchKey, status, limit, offset], queryFn: ({ signal }) => arenaAdmin.listMatches(status, limit, offset, signal), refetchInterval: 5000, retry: retryRead });
}
export function useSchedules(offset = 0) {
  return useQuery({ queryKey: [...scheduleKey, offset], queryFn: ({ signal }) => arenaAdmin.listSchedules(pageSize, offset, signal), retry: retryRead });
}
export function retryRead(failures: number, error: Error) {
  return !(error instanceof AdminApiError && [401, 403, 404].includes(error.status)) && failures < 1;
}

export function Notice({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  const expired = error instanceof AdminApiError && error.status === 401;
  return <div className={styles.error} role="alert">
    <span>{expired ? "세션이 만료되었습니다." : errorMessage(error)}</span>
    {expired ? <button className={styles.textButton} type="button" onClick={() => window.location.reload()}>다시 로그인</button>
      : retry && <button className={styles.textButton} type="button" onClick={retry}>다시 시도</button>}
  </div>;
}

export function ReadState({ query, label }: { query: { isPending: boolean; error: unknown; refetch: () => unknown }; label: string }) {
  return query.isPending ? <p className={styles.empty} role="status">{label} 불러오는 중…</p> : <Notice error={query.error} retry={query.refetch} />;
}

export function PageHeading({ title, detail, action }: { title: string; detail?: ReactNode; action?: ReactNode }) {
  return <header className={styles.pageHeading}>
    <div><h1>{title}</h1>{detail && <p className={styles.muted}>{detail}</p>}</div>{action}
  </header>;
}

export function SectionHeading({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <header className={styles.sectionHeading}><h2>{children}</h2>{action}</header>;
}

export function RefreshButton({ busy, onClick }: { busy: boolean; onClick: () => void }) {
  return <button type="button" className={styles.iconButton} aria-label="새로고침" title="새로고침" disabled={busy} onClick={onClick}><RefreshCw size={16} aria-hidden="true" /></button>;
}

export function ExternalLink({ href, children, className, newTab = false }: { href: string; children: ReactNode; className?: string; newTab?: boolean }) {
  return <a className={`${styles.external} ${className ?? ""}`} href={href} target={newTab ? "_blank" : undefined} rel={newTab ? "noreferrer" : undefined}>{children}<ArrowUpRight size={14} aria-hidden="true" /></a>;
}

export function Status({ tone, children }: { tone: "good" | "bad" | "warn" | "live" | "info" | "neutral"; children: ReactNode }) {
  return <span className={styles.status} data-tone={tone}>{children}</span>;
}

export function ModelStatus({ model }: { model: ArenaModel }) {
  return <Status tone={model.enabled ? "good" : model.active ? "warn" : "neutral"}>{model.enabled ? "사용 가능" : model.active ? "사용 불가" : "꺼짐"}</Status>;
}

export function MatchStatus({ status }: { status: string }) {
  const label = Object.hasOwn(matchFilters, status) ? matchFilters[status as MatchFilter] : status;
  const tone = status === "running" ? "live" : status === "queued" ? "info" : status === "completed" ? "good" : status === "interrupted" ? "bad" : status === "limit" ? "warn" : "neutral";
  return <Status tone={tone}>{label}</Status>;
}

export function ScheduleStatus({ status }: { status: Schedule["status"] }) {
  return <Status tone={status === "published" ? "good" : status === "cancelled" ? "bad" : "neutral"}>{scheduleLabels[status]}</Status>;
}

export function Pair({ white, black }: Pick<MatchSummary, "white" | "black">) {
  return <span className={styles.pair}><span>{modelName(white)}</span><small aria-hidden="true">vs</small><span className={styles.srOnly}>대</span><span>{modelName(black)}</span></span>;
}

export function isActiveMatch(match: MatchSummary) {
  return match.status === "running" || match.status === "queued";
}

export function matchHref(arenaBase: string, id: string) {
  return `${arenaBase.replace(/\/$/, "")}/live?match=${encodeURIComponent(id)}`;
}

const reasons: Record<string, string> = {
  operator_cancelled: "운영자 중단", worker_restart: "서버 재시작", policy_changed: "대국 규칙 변경", call_limit: "모델 호출 한도 도달",
  provider_auth: "제공자 인증 실패", provider_verification_required: "제공자 결제 수단 확인 필요", provider_rate_limit: "제공자 요청 한도 도달",
  provider_quota: "제공자 결제 또는 사용 한도 문제", provider_unavailable: "제공자 사용 불가", provider_timeout: "제공자 응답 시간 초과",
  provider_stream_interrupted: "제공자 응답 연결 끊김", provider_output_limit: "모델 출력 한도 도달", provider_refusal: "모델 응답 거부",
  provider_incomplete: "모델 응답 미완료", input_token_limit: "입력 토큰 한도 도달", output_token_limit: "출력 토큰 한도 도달",
  usage_unavailable: "토큰 사용량 확인 실패", checkmate: "체크메이트", resignation: "항복", time_forfeit: "시간 초과",
  time_insufficient_material: "시간 초과 · 메이트 가능 기물 부족", engine_adjudication: "엔진 판정", operator_adjudication: "운영자 판정", invalid_move: "유효한 수를 내지 못해 규칙패",
  insufficient_material: "메이트 가능 기물 부족", stalemate: "스테일메이트", fifty_moves: "50수 규칙", seventyfive_moves: "75수 규칙",
  threefold_repetition: "동일 포지션 3회 반복", fivefold_repetition: "동일 포지션 5회 반복", position_complete: "한 수 비교 완료",
};
export function matchReason(reason: string) {
  return Object.hasOwn(reasons, reason) ? reasons[reason] : reason;
}

export function DateTime({ value }: { value: string }) {
  return <time className={styles.time} dateTime={value}>{dateFormat.format(new Date(value))}</time>;
}

export function Pagination({ offset, count, next, onChange }: { offset: number; count: number; next?: boolean; onChange: (offset: number) => void }) {
  if (!offset && !next) return null;
  return <nav className={styles.pagination} aria-label="목록 페이지">
    <span className={styles.muted}>{count ? `${offset + 1}–${offset + count}번째 항목` : `${Math.floor(offset / pageSize) + 1} 페이지`}</span>
    <button type="button" className={styles.iconButton} aria-label="이전 페이지" disabled={offset === 0} onClick={() => onChange(offset - pageSize)}><ArrowLeft size={16} aria-hidden="true" /></button>
    <button type="button" className={styles.iconButton} aria-label="다음 페이지" disabled={!next} onClick={() => onChange(offset + pageSize)}><ArrowRight size={16} aria-hidden="true" /></button>
  </nav>;
}

export function Sheet({ title, subtitle, children, busy = false, dirty = false, onClose }: { title: string; subtitle?: ReactNode; children: ReactNode; busy?: boolean; dirty?: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const node = dialog.current!;
    const active = document.activeElement;
    node.showModal();
    return () => {
      node.close();
      if (active instanceof HTMLElement && active.isConnected) active.focus({ preventScroll: true });
    };
  }, []);
  function dismiss() {
    if (!busy && (!dirty || window.confirm("저장하지 않은 변경을 버릴까요?"))) onClose();
  }
  return <dialog ref={dialog} className={styles.sheet} aria-labelledby={id} onCancel={event => { event.preventDefault(); dismiss(); }}>
    <header className={styles.sheetHeading}>
      <div><h2 id={id}>{title}</h2>{subtitle && <div className={styles.muted}>{subtitle}</div>}</div>
      <button type="button" className={styles.iconButton} aria-label="닫기" onClick={dismiss} disabled={busy}><X size={19} aria-hidden="true" /></button>
    </header>
    <div className={styles.sheetBody}>{children}</div>
  </dialog>;
}
