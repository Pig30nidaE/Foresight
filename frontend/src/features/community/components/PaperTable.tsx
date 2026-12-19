"use client";

import { useState } from "react";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

type Props = {
  rows: string[][];
  onChange: (rows: string[][]) => void;
  onRemove: () => void;
};

export default function PaperTable({ rows, onChange, onRemove }: Props) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const [activeRow, setRow] = useState(1);
  const [activeColumn, setColumn] = useState(0);
  const last = rows[0].length - 1;
  const row = Math.min(activeRow, rows.length - 1);
  const column = Math.min(activeColumn, last);
  const cell = (r: number, c: number) => {
    const Cell = r ? "td" : "th";
    const hint = r ? (ko ? `${r}행 ${c + 1}열` : `Row ${r}, column ${c + 1}`) : (ko ? `열 제목 ${c + 1}` : `Heading ${c + 1}`);
    return <Cell key={c}>
      <textarea rows={1} aria-label={hint} placeholder={r ? undefined : hint} value={rows[r][c]} onFocus={() => { setRow(r || 1); setColumn(c); }}
        onChange={event => onChange(rows.with(r, rows[r].with(c, event.target.value)))} />
    </Cell>;
  };
  return <div className={styles.gridEditor}>
    <table aria-label={ko ? "표 편집" : "Edit table"}>
      <thead><tr>{rows[0].map((_, c) => cell(0, c))}</tr></thead>
      <tbody>{rows.slice(1).map((cells, i) => <tr key={i}>{cells.map((_, c) => cell(i + 1, c))}</tr>)}</tbody>
    </table>
    <div>
      <button type="button" onClick={() => onChange([...rows, rows[0].map(() => "")])}>{ko ? "+ 행" : "+ Row"}</button>
      <button type="button" onClick={() => onChange(rows.map(values => [...values, ""]))}>{ko ? "+ 열" : "+ Column"}</button>
      <button type="button" disabled={rows.length < 3} onClick={() => onChange(rows.toSpliced(row, 1))}>{ko ? `${row}행 삭제` : `Delete row ${row}`}</button>
      <button type="button" disabled={!last} onClick={() => onChange(rows.map(values => values.toSpliced(column, 1)))}>{ko ? `${column + 1}열 삭제` : `Delete column ${column + 1}`}</button>
      <button type="button" className="ml-auto text-chess-accent" onClick={onRemove}>{ko ? "표 삭제" : "Delete table"}</button>
    </div>
  </div>;
}
