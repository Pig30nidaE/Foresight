import { useEffect, useMemo, useRef } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { follow, moveLabel, type Analysis, type Position } from "./game";
import { Transfer } from "./Transfer";
import Glyph from "./Glyph";
import styles from "./analysis.module.css";

function notation(line: Position[]) {
  const rows: { number: number; w?: number; b?: number }[] = [];
  const alternatives: { at: number; node: Position; label: string }[] = [];
  for (let i = 1; i < line.length; ++i) {
    const { number, color } = line[i].move!;
    if (rows.at(-1)?.number !== number) rows.push({ number });
    rows[rows.length - 1][color] = i;
    for (const node of line[i - 1].next) {
      if (node === line[i]) continue;
      let label = moveLabel(node.move!);
      const reply = node.next[0];
      if (reply) label += `   ${moveLabel(reply.move!)}${reply.next.length ? " …" : ""}`;
      alternatives.push({ at: i - 1, node, label });
    }
  }
  return { rows, alternatives };
}

export default function Notation({ game, title, onChange, onEdit }: {
  game: Analysis;
  title: string;
  onChange: (next: Analysis) => void;
  onEdit: () => void;
}) {
  const ko = useSettings().language === "ko";
  const { line, ply } = game;
  const { rows, alternatives } = useMemo(() => notation(line), [line]);
  const list = useRef<HTMLDivElement>(null);
  const current = line[ply];
  useEffect(() => {
    const box = list.current;
    if (!box) return;
    const active = box.querySelector<HTMLButtonElement>("[aria-current='step']");
    if (box.contains(document.activeElement)) (active ?? box).focus({ preventScroll: true });
    if (!active) box.scrollTop = 0;
    else if (active.offsetTop < box.scrollTop) box.scrollTop = active.offsetTop - 4;
    else if (active.offsetTop + active.offsetHeight > box.scrollTop + box.clientHeight) {
      box.scrollTop = active.offsetTop + active.offsetHeight - box.clientHeight + 4;
    }
  }, [current]);

  const edit = ko ? "수 주석 및 편집" : "Annotate or edit move";
  const insert = ko ? "원고에 삽입" : "Insert in article";
  const controls = [
    ["first", 0, ko ? "처음" : "First"], ["previous", ply - 1, ko ? "이전" : "Previous"],
    ["next", ply + 1, ko ? "다음" : "Next"], ["last", line.length - 1, ko ? "끝" : "Last"],
  ] as const;

  return <>
    <div className={styles.recordHeading}>
      <button type="button" onClick={onEdit} title={edit} aria-label={edit}>{ko ? "기보" : "Moves"}<Glyph name="pen" /></button>
      <Transfer game={game} action="forum" title={title} label={insert}><Glyph name="insert" /></Transfer>
      <span>{ko ? "백  /  흑" : "White / Black"}</span>
    </div>
    <div className={styles.record} ref={list} role="group" aria-label={ko ? "기보" : "Moves"} tabIndex={-1}>
      {!rows.length && <p>{ko ? "체스판에서 첫 수를 두세요." : "Play a move on the board."}</p>}
      {rows.map(row => <div key={row.number} className={styles.moveRow}>
        <span>{row.number}.</span>
        {([row.w, row.b]).map((index, side) => {
          if (!index) return <span key={side} />;
          const node = line[index];
          const active = index === ply;
          return <button type="button" key={side} title={node.comment || (active ? edit : moveLabel(node.move!))}
            aria-label={moveLabel(node.move!)} aria-current={active ? "step" : undefined} data-future={index > ply}
            tabIndex={index === Math.max(1, ply) ? 0 : -1}
            onClick={() => active ? onEdit() : onChange({ ...game, ply: index })}>
            {node.move!.san}{node.nags.join("")}{node.comment && <sup>*</sup>}
          </button>;
        })}
      </div>)}
    </div>
    {current.comment && <button type="button" className={styles.comment} onClick={onEdit} title={current.comment}>{current.comment}</button>}
    <div className={styles.alternatives}>
      <span>{ko ? "변화도" : "Variations"}</span>
      <div>{alternatives.length ? alternatives.map(({ at, node, label }, i) => <button key={i}
        onClick={() => onChange(follow(game, at, node))}>{label}</button>) : <span>{ko ? "다른 수를 두어 추가" : "Play an alternative move"}</span>}</div>
    </div>
    <nav className={styles.controls} aria-label={ko ? "기보 이동" : "Move navigation"}>
      {controls.map(([glyph, to, label]) => <button key={glyph} type="button" disabled={to === ply || to < 0 || to >= line.length}
        aria-label={label} title={label} onClick={() => onChange({ ...game, ply: to })}><Glyph name={glyph} /></button>)}
    </nav>
  </>;
}
