import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { arenaAdmin, type Credit, type Usage, type UsagePeriod } from "@/features/arena/admin/client";
import { modelName } from "@/features/arena/data/format";
import { DateTime, Notice, PageHeading, ReadState, RefreshButton, SectionHeading, Sheet, retryRead, useProviders } from "./console-shared";
import styles from "./admin.module.css";

const usageKey = ["arena-admin", "usage"] as const;
const periods: Record<UsagePeriod, string> = { "24h": "최근 24시간", "7d": "최근 7일", "30d": "최근 30일", all: "전체 기간" };
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const count = new Intl.NumberFormat("ko-KR");

function money(value: number) {
  return value > 0 && value < .01 ? "$0.01 미만" : dollars.format(value);
}

/** A total that leaves out models without a known price is only a lower bound. */
function cost(item: { cost_usd: number; unpriced: boolean }) {
  if (!item.unpriced) return money(item.cost_usd);
  return item.cost_usd ? `${money(item.cost_usd)} 이상` : "단가 없음";
}

function Balance({ title, remaining, total, children, action }: { title: string; remaining: number; total: number | null; children: React.ReactNode; action?: React.ReactNode }) {
  return <section className={styles.balance} aria-label={`${title} 크레딧`} data-low={total ? remaining / total < .2 : undefined}>
    <header><b>{title}</b>{action}</header>
    <strong>{dollars.format(remaining)}{total != null && <small> / {dollars.format(total)} 남음</small>}</strong>
    {total ? <progress max={total} value={Math.max(0, Math.min(total, remaining))} aria-label={`${title} 남은 크레딧`} /> : null}
    {children}
  </section>;
}

function CreditEditor({ credit, onClose }: { credit: Credit | null; onClose: () => void }) {
  const client = useQueryClient();
  const providers = useProviders();
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
  const initial = { provider: credit?.provider ?? "", amount: credit ? String(credit.amount_usd) : "",
    since: credit ? new Date(credit.since).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }) : today };
  const [form, setForm] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const dirty = form.provider !== initial.provider || form.amount !== initial.amount || form.since !== initial.since;
  async function save(amount: number | null) {
    if (saving) return;
    setSaving(true); setError(null);
    try {
      await arenaAdmin.saveCredit(form.provider, { amount_usd: amount, since: `${form.since}T00:00:00+09:00` });
      await client.invalidateQueries({ queryKey: usageKey });
      onClose();
    } catch (err) { setError(err); setSaving(false); }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void save(Number(form.amount));
  }
  return <Sheet title="크레딧 입력" subtitle="시작일부터 경기에 쓴 비용을 빼서 남은 금액을 추정합니다." dirty={dirty} busy={saving} onClose={onClose}>
    <form onSubmit={submit}>
      <fieldset className={styles.fields} disabled={saving}>
        <label className={styles.formField}>제공자<select required disabled={!!credit} value={form.provider} onChange={event => setForm({ ...form, provider: event.target.value })}>
          <option value="">선택</option>{providers.data?.providers.filter(item => item.id !== "ollama").map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select></label>
        <label className={styles.formField}>받은 금액 (달러)<input required type="number" inputMode="decimal" min="0" max="1000000" step="0.01" value={form.amount} onChange={event => setForm({ ...form, amount: event.target.value })} /></label>
        <label className={styles.formField}>시작일<input required type="date" max={today} value={form.since} onChange={event => setForm({ ...form, since: event.target.value })} /></label>
        <Notice error={error} />
        <div className={styles.actions}><button type="submit" className={styles.primary} disabled={!dirty}>{saving ? "저장 중…" : "저장"}</button>
          {credit && <button type="button" className={styles.textButton} data-tone="bad" onClick={() => void save(null)}>입력한 크레딧 지우기</button>}</div>
      </fieldset>
    </form>
  </Sheet>;
}

function Balances({ data, edit }: { data: Usage; edit: (credit: Credit) => void }) {
  const ollama = data.ollama && !("error" in data.ollama) ? data.ollama : null;
  if (!data.ollama && !data.credits.length) return <p className={styles.empty}>입력한 크레딧이 없습니다.</p>;
  return <div className={styles.balances}>
    {data.ollama && !ollama && <p className={styles.error} role="alert">올라마 잔액을 불러오지 못했습니다.</p>}
    {ollama && <Balance title="Ollama" remaining={(ollama.remaining_usd ?? 0) + (ollama.purchased_usd ?? 0)} total={ollama.allowance_usd != null ? ollama.allowance_usd + (ollama.purchased_usd ?? 0) : null}>
      <p className={styles.muted}>올라마가 알려 준 잔액{ollama.purchased_usd ? ` · 따로 산 크레딧 ${dollars.format(ollama.purchased_usd)} 포함` : ""}</p>
      {ollama.resets_at && <p className={styles.muted}>다음 충전 <DateTime value={ollama.resets_at} /></p>}
    </Balance>}
    {data.credits.map(credit => <Balance key={credit.provider} title={data.providers.find(item => item.provider === credit.provider)?.label ?? credit.provider} remaining={credit.remaining_usd} total={credit.amount_usd}
      action={<button type="button" className={styles.textButton} onClick={() => edit(credit)}>수정</button>}>
      <p className={styles.muted}>추정 · 경기에 {cost({ cost_usd: credit.spent_usd, unpriced: credit.unpriced })} 사용</p>
      <p className={styles.muted}>시작 <DateTime value={credit.since} /></p>
    </Balance>)}
  </div>;
}

export function UsagePage() {
  const [period, setPeriod] = useState<UsagePeriod>("30d");
  const [editing, setEditing] = useState<Credit | "new" | null>(null);
  const query = useQuery({ queryKey: [...usageKey, period], queryFn: ({ signal }) => arenaAdmin.getUsage(period, signal), refetchInterval: 60_000, retry: retryRead });
  const data = query.data;
  const ollama = data?.ollama && !("error" in data.ollama) ? data.ollama : null;
  const total = data && { cost_usd: data.providers.reduce((sum, item) => sum + item.cost_usd, 0), unpriced: data.providers.some(item => item.unpriced) };
  const unmetered = data?.providers.reduce((sum, item) => sum + item.unmetered, 0);
  return <div className={styles.workspace}>
    <PageHeading title="사용량" detail="경기에 쓴 토큰과 비용, 남은 크레딧" action={<button type="button" className={styles.primary} onClick={() => setEditing("new")}>크레딧 입력</button>} />
    <ReadState query={query} label="사용량" />
    {data && <section aria-label="남은 크레딧"><SectionHeading>남은 크레딧</SectionHeading><div style={{ marginTop: 14 }}><Balances data={data} edit={setEditing} /></div></section>}
    <div className={styles.toolbar}>
      <select className={styles.select} aria-label="기간" value={period} onChange={event => setPeriod(event.target.value as UsagePeriod)}>
        {Object.entries(periods).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
      <div className={styles.toolbarEnd}>{total && <span className={styles.muted}>합계 {cost(total)}</span>}<RefreshButton busy={query.isFetching} onClick={() => void query.refetch()} /></div>
    </div>
    {data && <section aria-label="경기 사용량">
      <SectionHeading>경기 사용량</SectionHeading>
      {data.providers.length ? <div className={styles.tableWrap} tabIndex={0} aria-label="제공자와 모델별 사용량"><table>
        <thead><tr><th scope="col">제공자 · 모델</th>{["요청", "입력 토큰", "출력 토큰", "비용"].map(title => <th key={title} scope="col" className={styles.number}>{title}</th>)}</tr></thead>
        {data.providers.map(item => <tbody key={item.provider}>
          <tr><th scope="rowgroup">{item.label}</th><td className={styles.number}><strong>{count.format(item.requests)}</strong></td><td className={styles.number}><strong>{count.format(item.input_tokens)}</strong></td>
            <td className={styles.number}><strong>{count.format(item.output_tokens)}</strong></td><td className={styles.number}><strong>{cost(item)}</strong></td></tr>
          {item.models.map(model => <tr key={model.model}><td style={{ paddingInlineStart: 26 }}>{modelName(model.model)}</td><td className={styles.number}>{count.format(model.requests)}</td>
            <td className={styles.number}>{count.format(model.input_tokens)}</td><td className={styles.number}>{count.format(model.output_tokens)}</td><td className={styles.number}>{cost(model)}</td></tr>)}
        </tbody>)}
      </table></div> : <p className={styles.empty}>이 기간에 모델을 부른 경기가 없습니다.</p>}
      <p className={styles.muted} style={{ marginTop: 10 }}>비용은 공개 단가로 계산한 추정치입니다. 한 수 시험과 응답이 끊긴 요청은 빠져 있습니다.{unmetered ? ` 토큰 수를 받지 못한 요청 ${count.format(unmetered)}건은 0으로 계산했습니다.` : ""}</p>
    </section>}
    {ollama && <section aria-label="올라마 계정 사용량">
      <SectionHeading action={<span className={styles.muted}>{periods[ollama.range]}</span>}>올라마 계정 전체 사용량</SectionHeading>
      {ollama.models.length ? <div className={styles.tableWrap} tabIndex={0} aria-label="올라마 모델별 사용량"><table>
        <thead><tr><th scope="col">모델</th>{["요청", "입력 토큰", "출력 토큰", "차감된 크레딧"].map(title => <th key={title} scope="col" className={styles.number}>{title}</th>)}</tr></thead>
        <tbody>{ollama.models.map(model => <tr key={model.model}><td>{model.model}</td><td className={styles.number}>{count.format(model.requests)}</td>
          <td className={styles.number}>{model.input_tokens == null ? "—" : count.format(model.input_tokens)}</td><td className={styles.number}>{model.output_tokens == null ? "—" : count.format(model.output_tokens)}</td><td className={styles.number}>{money(model.cost_usd)}</td></tr>)}
          <tr><th scope="row">합계</th><td className={styles.number}><strong>{count.format(ollama.requests)}</strong></td><td /><td /><td className={styles.number}><strong>{money(ollama.cost_usd)}</strong></td></tr></tbody>
      </table></div> : <p className={styles.empty}>이 기간에 올라마를 쓴 기록이 없습니다.</p>}
      <p className={styles.muted} style={{ marginTop: 10 }}>올라마가 집계한 값이며 경기 밖에서 쓴 것도 들어갑니다. 최근 사용은 늦게 반영될 수 있습니다.</p>
    </section>}
    {editing && <CreditEditor credit={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
  </div>;
}
