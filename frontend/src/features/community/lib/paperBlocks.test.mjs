import test from "node:test";
import assert from "node:assert/strict";
import {
  blankTable, nextFootnoteNumber, paragraph, readBlocks, referenceCaption,
  referenceFields, removeBlock, writeBlocks,
} from "./paperBlocks.ts";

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

test("middle dots in citation titles and publishers are not mistaken for field boundaries", () => {
  const source = { type: "reference", label: "참고문헌", caption: referenceCaption("", "백 · 흑"), url: "https://example.org/ref?a=1&b=2" };
  const publisher = "A · B & C";
  const title = "역슬래시\\] *둘* <제목> &#183; · · 개정판";
  const blocks = [source, paragraph("Between sources"), { ...source, label: "Reference", caption: referenceCaption(publisher, title) }];
  const body = writeBlocks(blocks);
  assert.ok(body.includes("[백 &#183; 흑]("));
  const reopened = readBlocks(body);
  assert.deepEqual(referenceFields(reopened[0].caption), { publisher: "", title: "백 · 흑" });
  assert.deepEqual(referenceFields(reopened[2].caption), { publisher, title });
  const legacy = "**Reference**　[A & B · Original [2023]](https://example.org/ref)\n\n## Section";
  assert.deepEqual(readBlocks(legacy).map(b => b.type), ["reference", "heading"]);
  assert.equal(writeBlocks(readBlocks(legacy)), legacy);
});

test("multi-paragraph notes stay editable and raw definitions reserve their numbers", () => {
  const blocks = [paragraph("분석[^1]"), { type: "footnote", number: 1, text: "하나\n둘\n\n셋\n" }];
  const body = writeBlocks(blocks);
  assert.equal(body, "분석[^1]\n\n[^1]: 하나\n    둘\n    \n    셋\n    ");
  assert.deepEqual(readBlocks(body), blocks);
  assert.equal(nextFootnoteNumber(body + "\n\n[^2]: legacy\ncontinuation"), 3);
  assert.equal(nextFootnoteNumber("Imported[^1] and [^3]"), 2);
});

test("deleting a note removes only its live Markdown references, even after a draft reload", () => {
  const body = "백[^2] 흑[^1] 다시[^2] `[^2]` \\[^2]\n\n[^1]: 첫째\n\n[^2]: ";
  const kept = removeBlock(readBlocks(body), 2);
  assert.equal(writeBlocks(kept), "백 흑[^1] 다시 `[^2]` \\[^2]\n\n[^1]: 첫째");
  const duplicate = readBlocks("흑[^1]\n\n[^1]: 원본\n\n[^1]: ");
  assert.equal(writeBlocks(removeBlock(duplicate, 2)), "흑[^1]\n\n[^1]: 원본");
  assert.deepEqual(removeBlock([blankTable()], 0), [paragraph()]);
});

test("existing GFM and fenced examples are not silently converted to editable tables", () => {
  const source = "## Intro\n\n```md\n\n| name |\n| --- |\n| text |\n\n```\n\n<div>HTML</div>\n\n[^4]: existing note";
  assert.deepEqual(readBlocks(source), [paragraph(source)]);
  const old = "| num |\n| :---: |\n|     x  |\n\n- [ ] task";
  assert.equal(writeBlocks(readBlocks(old)), old);
});
