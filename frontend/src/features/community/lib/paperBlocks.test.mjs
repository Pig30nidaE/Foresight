import test from "node:test";
import assert from "node:assert/strict";
import { blankTable, paragraph, readBlocks, writeBlocks } from "./paperBlocks.ts";

test("a Markdown table can be edited again without losing escapes, newlines or neighboring prose", () => {
  const table = blankTable();
  table.rows[0] = ["수순", "포지션", "결과", "공백"];
  table.rows[1] = ["1.e4 | e5", "흑 차례\n변화도", "*", ""];
  table.rows[2] = [" 2.Nf3 ", "Nc6", "", ""];
  const manuscript = [paragraph("Some **prose**."), { type: "heading", text: "Replies" }, table, { type: "footnote", number: 1, text: "Note" }];
  const source = writeBlocks(manuscript);
  assert.match(source, /\| 1\.e4 \\\| e5 \| 흑 차례<br>변화도 \| \* \|  \|/);
  const reopened = readBlocks(source);
  assert.deepEqual(reopened, manuscript);
  reopened[2].rows[1][2] = "1-0";
  assert.equal(writeBlocks(reopened), source.replace("| * |", "| 1-0 |"));
});

test("escaped separators keep later columns in place and literal break tags differ from real line breaks", () => {
  const table = blankTable();
  table.rows[0] = ["수순", "경로", "평가", "빈칸"];
  table.rows[1] = ["A\\|B", "C\\\\|D", "첫 줄\n둘째 줄", ""];
  table.rows[2] = ["<br>", "\\<br>", "끝\\\n다음", "옆 칸"];
  const source = writeBlocks([table]);
  assert.ok(source.includes(String.raw`| A\\\|B | C\\\\\|D | 첫 줄<br>둘째 줄 |  |`));
  assert.ok(source.includes(String.raw`| \<br> | \\\<br> | 끝\\<br>다음 | 옆 칸 |`));
  assert.deepEqual(readBlocks(source), [table]);
});

test("existing GFM and fenced examples are not silently converted to editable tables", () => {
  const source = "## Intro\n\n```md\n\n| name |\n| --- |\n| text |\n\n```\n\n<div>HTML</div>\n\n[^4]: existing note";
  assert.deepEqual(readBlocks(source), [paragraph(source)]);
  const old = "| num |\n| :---: |\n|     x  |\n\n- [ ] task";
  assert.equal(writeBlocks(readBlocks(old)), old);
});
