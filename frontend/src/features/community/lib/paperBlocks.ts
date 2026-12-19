export type TextBlock = { type: "prose" | "heading" | "quote" | "footnote"; text: string; number?: number };
export type TableBlock = { type: "table"; rows: string[][] };
export type ReferenceBlock = { type: "reference"; label: string; title: string; publisher: string; url: string };
export type PaperBlock = TextBlock | TableBlock | ReferenceBlock;

export function paragraph(text = ""): TextBlock {
  return { type: "prose", text };
}

export function blankTable(): TableBlock {
  return { type: "table", rows: Array.from({ length: 3 }, () => ["", "", "", ""]) };
}

/** Only claim our own Markdown subset. Preserve arbitrary GFM, HTML and code as source. */
function parseBlock(text: string): PaperBlock {
  if (/^## [^\n]*$/.test(text)) return { type: "heading", text: text.slice(3) };
  const reference = text.match(/^\*\*(참고문헌|Reference)\*\*　\[(.+)\]\((https?:\/\/[^\s)]+)\)$/);
  if (reference) {
    const [, label, caption, url] = reference;
    const [publisher, title] = caption.split(" · ");
    return { type: "reference", label, title: title ?? publisher, publisher: title ? publisher : "", url };
  }
  const note = text.match(/^\[\^(\d+)\]: (.*)$/);
  if (note) return { type: "footnote", number: Number(note[1]), text: note[2] };
  const lines = text.split("\n");
  if (lines.every(line => line.startsWith("> "))) return { type: "quote", text: lines.map(line => line.slice(2)).join("\n") };
  if (lines.length >= 3 && lines.every(line => line.startsWith("|") && line.endsWith("|")) && /^\|(?: --- \|)+$/.test(lines[1])) {
    const rows = lines.filter((_, i) => i !== 1).map(line => line.slice(1, -1).split(/(?<!\\)\|/).map(value =>
      value.slice(1, -1).replaceAll("\\|", "|").replaceAll("<br>", "\n"),
    ));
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
      const lines = block.rows.map(row => `| ${row.map(value => value.replaceAll("|", "\\|").replaceAll("\n", "<br>")).join(" | ")} |`);
      lines.splice(1, 0, `|${" --- |".repeat(block.rows[0].length)}`);
      return lines.join("\n");
    }
    case "reference": {
      const caption = [block.publisher, block.title].filter(Boolean).join(" · ");
      return `**${block.label}**　[${caption}](${block.url})`;
    }
    case "heading": return `## ${block.text}`;
    case "quote": return `> ${block.text.replaceAll("\n", "\n> ")}`;
    case "footnote": return `[^${block.number}]: ${block.text}`;
    case "prose": return block.text;
  }
}

export function writeBlocks(blocks: PaperBlock[]) {
  return blocks.map(writeBlock).join("\n\n");
}
