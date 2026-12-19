import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import { unified } from "unified";
import { visit } from "unist-util-visit";

export type TextBlock = { type: "prose" | "heading" | "quote" | "footnote"; text: string; number?: number };
export type TableBlock = { type: "table"; rows: string[][] };
export type ReferenceBlock = { type: "reference"; label: string; caption: string; url: string };
export type PaperBlock = TextBlock | TableBlock | ReferenceBlock;

export function paragraph(text = ""): TextBlock {
  return { type: "prose", text };
}

export function blankTable(): TableBlock {
  return { type: "table", rows: Array.from({ length: 3 }, () => ["", "", "", ""]) };
}

// GFM pairs backslashes before a separator. A pipe needs one more escape;
// a real line break must leave <br> unescaped, unlike literal cell text.
function writeCell(value: string) {
  return value.replace(/(?<!\\)(\\*)(\||<br>|\n)/g, (_, slashes: string, token: string) =>
    slashes + slashes + (token === "\n" ? "<br>" : "\\" + token));
}

function readCell(value: string) {
  return value.slice(1, -1).replace(/(?<!\\)(\\*)(\||<br>)/g, (_, slashes: string, token: string) =>
    slashes.slice(0, slashes.length >> 1) + (token === "<br>" && slashes.length % 2 === 0 ? "\n" : token));
}

// The visible middle dot separates the two form fields. Encode dots inside
// either field so reopening a title-only citation never invents a publisher.
function writeCaption(value: string) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll(/(?<= )·(?= )/g, "&#183;").replaceAll(/[\\[\]*_~`]/g, "\\$&");
}

export function referenceCaption(publisher: string, title: string) {
  return publisher ? `${writeCaption(publisher)} · ${writeCaption(title)}` : writeCaption(title);
}

export function readCaption(value: string) {
  return value.replaceAll(/\\([\\[\]*_~`])/g, "$1").replaceAll("&#183;", "·")
    .replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");
}

export function referenceFields(caption: string) {
  const split = caption.indexOf(" · ");
  return split < 0
    ? { title: readCaption(caption), publisher: "" }
    : { title: readCaption(caption.slice(split + 3)), publisher: readCaption(caption.slice(0, split)) };
}

/** Only claim our own Markdown subset. Preserve arbitrary GFM, HTML and code as source. */
function parseBlock(text: string): PaperBlock {
  if (/^## [^\n]*$/.test(text)) return { type: "heading", text: text.slice(3) };
  const reference = text.match(/^\*\*(참고문헌|Reference)\*\*　\[(.+)\]\((https?:\/\/[^\s)]+)\)$/);
  if (reference) {
    const [, label, caption, url] = reference;
    return { type: "reference", label, caption, url };
  }
  const note = text.match(/^\[\^(\d+)\]: (.*(?:\n    .*)*)$/);
  if (note) return { type: "footnote", number: Number(note[1]), text: note[2].replaceAll("\n    ", "\n") };
  const lines = text.split("\n");
  if (lines.every(line => line.startsWith("> "))) return { type: "quote", text: lines.map(line => line.slice(2)).join("\n") };
  if (lines.length >= 3 && lines.every(line => line.startsWith("|") && line.endsWith("|")) && /^\|(?: --- \|)+$/.test(lines[1])) {
    const rows = lines.filter((_, i) => i !== 1).map(line => line.slice(1, -1).split(/(?<!\\)\|/).map(readCell));
    if (rows.every(row => row.length === rows[0].length)) return { type: "table", rows };
  }
  return paragraph(text);
}

export function readBlocks(body: string): PaperBlock[] {
  if (body.includes("```") || body.includes("~~~")) return [paragraph(body)];
  const blocks = body.split("\n\n").map(parseBlock);
  return writeBlocks(blocks) === body ? blocks : [paragraph(body)];
}

function writeBlock(block: PaperBlock) {
  switch (block.type) {
    case "table": {
      const lines = block.rows.map(row => `| ${row.map(writeCell).join(" | ")} |`);
      lines.splice(1, 0, `|${" --- |".repeat(block.rows[0].length)}`);
      return lines.join("\n");
    }
    case "reference": return `**${block.label}**　[${block.caption}](${block.url})`;
    case "heading": return `## ${block.text}`;
    case "quote": return `> ${block.text.replaceAll("\n", "\n> ")}`;
    case "footnote": return `[^${block.number}]: ${block.text.replaceAll("\n", "\n    ")}`;
    case "prose": return block.text;
  }
}

export function writeBlocks(blocks: PaperBlock[]) {
  return blocks.map(writeBlock).join("\n\n");
}

export function nextFootnoteNumber(body: string) {
  // An imported definition may still be in a prose block alongside arbitrary Markdown.
  const used = new Set<string>();
  for (const match of body.matchAll(/\[\^(\d+)\]/g)) used.add(match[1]);
  let number = 1;
  while (used.has(String(number))) number++;
  return number;
}

export function removeBlock(blocks: PaperBlock[], index: number): PaperBlock[] {
  const removed = blocks[index];
  const next = blocks.toSpliced(index, 1);
  if (!next.length) return [paragraph()];
  if (removed.type !== "footnote") return next;

  const id = String(removed.number);
  const body = writeBlocks(next);
  if (!body.includes(`[^${id}]`)) return next;
  // Parse with the definition present so GFM can distinguish real references
  // from escaped text, code samples and unrelated numbers.
  const tree = unified().use(remarkParse).use(remarkGfm).parse(`${body}\n\n[^${id}]: `);
  let start = 0;
  let result = "";
  let stillDefined = false;
  visit(tree, node => {
    if (node.type !== "footnoteDefinition" && node.type !== "footnoteReference") return;
    const from = node.position?.start.offset;
    const to = node.position?.end.offset;
    if (node.identifier !== id || from === undefined || to === undefined || from >= body.length) return;
    if (node.type === "footnoteDefinition") stillDefined = true;
    else {
      result += body.slice(start, from);
      start = to;
    }
  });
  return !start || stillDefined ? next : readBlocks(result + body.slice(start));
}
