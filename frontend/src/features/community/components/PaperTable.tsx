"use client";

import { memo, useState, type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "@/shared/lib/i18n";
import type { PaperBlock, TableBlock } from "../lib/paperBlocks";
import styles from "./forum-paper.module.css";

type TableEdit = {
  index: number;
  setBlocks: Dispatch<SetStateAction<PaperBlock[]>>;
};

type RowProps = TableEdit & {
  row: number;
  cells: string[];
  ko: boolean;
  setRow: (row: number) => void;
  setColumn: (column: number) => void;
};

const EditableRow = memo(function EditableRow({ row, cells, ko, setRow, setColumn, index, setBlocks }: RowProps) {
  const Cell = row ? "td" : "th";
  return <tr>{cells.map((value, c) => {
    const hint = row ? (ko ? `${row}행 ${c + 1}열` : `Row ${row}, column ${c + 1}`) : (ko ? `열 제목 ${c + 1}` : `Heading ${c + 1}`);
    return <Cell key={c}>
      <textarea rows={1} aria-label={hint} placeholder={row ? undefined : hint} value={value}
        onFocus={() => { setRow(row || 1); setColumn(c); }}
        onChange={event => {
          const updated = cells.with(c, event.target.value);
          setBlocks(blocks => {
            const table = blocks[index] as TableBlock;
            return blocks.with(index, { type: "table", rows: table.rows.with(row, updated) });
          });
        }} />
    </Cell>;
  })}</tr>;
});

type Props = TableEdit & { rows: string[][]; onRemove: () => void };

export default function PaperTable({ rows, index, setBlocks, onRemove }: Props) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const [activeRow, setRow] = useState(1);
  const [activeColumn, setColumn] = useState(0);
  const last = rows[0].length - 1;
  const row = Math.min(activeRow, rows.length - 1);
  const column = Math.min(activeColumn, last);
  const onChange = (next: string[][]) => setBlocks(blocks => blocks.with(index, { type: "table", rows: next }));
  const edit = { index, setBlocks, ko, setRow, setColumn };
  return <div className={styles.gridEditor}>
    <table aria-label={ko ? "표 편집" : "Edit table"}>
      <thead><EditableRow {...edit} row={0} cells={rows[0]} /></thead>
      <tbody>{rows.slice(1).map((cells, i) => <EditableRow key={i + 1} {...edit} row={i + 1} cells={cells} />)}</tbody>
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
