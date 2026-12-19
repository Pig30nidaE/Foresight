"use client";

import { memo, useRef, useState, type Dispatch, type RefObject, type SetStateAction } from "react";
import { Bold, Code2, Import, List, MoreHorizontal, PenLine } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import {
  blankTable, nextFootnoteNumber, paragraph, readBlocks, readCaption, referenceCaption,
  referenceFields, removeBlock, writeBlocks, type PaperBlock, type TextBlock,
} from "../lib/paperBlocks";
import { FORUM_BODY_LIMIT, FORUM_TITLE_LIMIT, PAPER_LIMITS } from "../lib/forumPaper";
import type { Paper } from "../api";
import ForumImageUploadButton from "./ForumImageUploadButton";
import CommunityDialog from "./CommunityDialog";
import PaperTable from "./PaperTable";
import styles from "./forum-paper.module.css";

type Props = {
  title: string;
  setTitle: (value: string) => void;
  blocks: PaperBlock[];
  setBlocks: Dispatch<SetStateAction<PaperBlock[]>>;
  paper: Paper;
  changePaper: (changes: Partial<Paper>) => void;
  move: string;
  canUpload: boolean;
  onUploadChange: (active: boolean) => void;
  setError: (value: string) => void;
  onBoardOpen: () => void;
  thumbnail: string | null;
  setThumbnail: (url: string | null) => void;
};

type TextFieldProps = {
  block: TextBlock;
  index: number;
  hint: string;
  activeRef: RefObject<number>;
  fieldsRef: RefObject<Map<number, HTMLTextAreaElement>>;
  setBlocks: Props["setBlocks"];
};

const TextField = memo(function TextField({ block, index, hint, activeRef, fieldsRef, setBlocks }: TextFieldProps) {
  const field = <textarea ref={el => { if (el) fieldsRef.current.set(index, el); else fieldsRef.current.delete(index); }}
    className={block.type === "heading" ? styles.subheading : block.type === "quote" ? styles.quote : undefined}
    aria-label={hint} placeholder={!index || block.type !== "prose" ? hint : undefined} rows={1} value={block.text}
    onFocus={() => { activeRef.current = index; }}
    onChange={e => {
      const text = e.target.value;
      setBlocks(current => current.with(index, { ...block, text }));
    }} />;
  return block.type === "footnote" ? <label className={styles.footnote}><b>{hint}</b>{field}</label> : field;
});

export default function ForumPaperEditor({ title, setTitle, blocks, setBlocks, paper, changePaper, move, canUpload, onUploadChange, setError, onBoardOpen, thumbnail, setThumbnail }: Props) {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const [more, setMore] = useState(false);
  const [source, setSource] = useState(false);
  const [reference, setReference] = useState<number>();
  const selected = reference !== undefined ? blocks[reference] : undefined;
  const citation = selected?.type === "reference" ? { ...referenceFields(selected.caption), url: selected.url } : undefined;
  const fields = useRef(new Map<number, HTMLTextAreaElement>());
  const active = useRef(0);
  const note = useRef<HTMLTextAreaElement>(null);
  const summary = useRef<HTMLTextAreaElement>(null);
  const ply = paper.ply ?? 0;
  const uploadProps = { onError: setError, onUploadChange, className: styles.button, onUnavailable: canUpload ? undefined : () => setError(t("forum.error.loginRequired")) };

  function focus(index: number, start?: number, end = start) {
    requestAnimationFrame(() => {
      const field = fields.current.get(index);
      field?.focus();
      if (field && start !== undefined) field.setSelectionRange(start, end ?? start);
    });
  }
  function insert(block: PaperBlock) {
    const i = Math.min(active.current, blocks.length - 1);
    const current = blocks[i];
    const field = fields.current.get(i);
    const table = block.type === "table";
    const converting = !table && (current.type === "heading" || current.type === "quote")
      && field && field.selectionStart !== field.selectionEnd;
    if (!field || (current.type !== "prose" && !converting)) {
      setBlocks(blocks.toSpliced(i + 1, 0, block, paragraph()));
      focus(i + (table ? 2 : 1));
      return;
    }
    const left = current.text.slice(0, field.selectionStart);
    const right = current.text.slice(table ? field.selectionStart : field.selectionEnd);
    const inserted = [block];
    if (left) inserted.unshift({ ...current, text: left });
    if (right) inserted.push({ ...current, text: right });
    else if (table || blocks[i + 1]?.type !== "prose") inserted.push(paragraph());
    setBlocks(blocks.toSpliced(i, 1, ...inserted));
    focus(i + Number(Boolean(left)) + Number(table));
  }
  function format(type: "heading" | "quote" | "bold" | "list" | "code" | "footnote") {
    const i = fields.current.has(active.current) ? active.current : blocks.findIndex(item => item.type === "prose");
    const block = blocks[i];
    const field = fields.current.get(i);
    if (!field || !("text" in block)) {
      setBlocks([...blocks, paragraph()]);
      focus(blocks.length);
      return;
    }
    const { selectionStart: a, selectionEnd: b } = field;
    const selected = block.text.slice(a, b);
    if (type === "heading" || type === "quote") {
      if (block.type === type) { setBlocks(blocks.with(i, paragraph(block.text))); focus(i); }
      else {
        active.current = i;
        insert({ type, text: selected });
      }
      return;
    }
    if (type === "footnote") {
      const number = nextFootnoteNumber(writeBlocks(blocks));
      setBlocks([...blocks.with(i, { ...block, text: `${block.text.slice(0,b)}[^${number}]${block.text.slice(b)}` }), { type, number, text: "" }]);
      focus(blocks.length);
      return;
    }
    const marker = type === "bold" ? "**" : type === "code" ? "`" : "- ";
    const start = type === "list" && a ? block.text.lastIndexOf("\n", a - 1) + 1 : a;
    const text = block.text.slice(start, b);
    const wrapped = type === "list" ? marker + text.replaceAll("\n", "\n- ") : marker + text + marker;
    setBlocks(blocks.with(i, { ...block, text: block.text.slice(0, start) + wrapped + block.text.slice(b) }));
    focus(i, start + marker.length, start + marker.length + text.length);
  }
  function remove(index: number) {
    const next = removeBlock(blocks, index);
    setBlocks(next);
    focus(Math.max(0, Math.min(index - 1, next.length - 1)));
  }
  function appendImage(url: string) {
    const image = `![${ko ? "이미지 설명" : "Image description"}](${url.replace(/[()\s]/g, c => c === "(" ? "%28" : c === ")" ? "%29" : encodeURIComponent(c))})`;
    setBlocks(current => [...current, paragraph(image), paragraph()]);
  }
  return <article className={styles.paper}>
    <div className={styles.format} role="group" aria-label={ko ? "서식" : "Formatting"}>
      <button type="button" disabled={source} onClick={() => format("heading")}>{ko ? "소제목" : "Heading"}</button><i aria-hidden />
      <button type="button" disabled={source} aria-label={ko ? "굵게" : "Bold"} onClick={() => format("bold")}><Bold size={15} strokeWidth={3} /></button>
      <button type="button" disabled={source} onClick={() => format("quote")}>{ko ? "인용" : "Quote"}</button>
      <button type="button" disabled={source} onClick={() => insert(blankTable())}>{ko ? "표" : "Table"}</button><i aria-hidden />
      <button type="button" disabled={source} onClick={() => format("footnote")}>{ko ? "각주" : "Footnote"}</button>
      <button type="button" disabled={source} onClick={() => setReference(blocks.length)}>{ko ? "참고문헌" : "Reference"}</button>
      <button type="button" aria-expanded={more} onClick={() => setMore(!more)} aria-label={ko ? "추가 도구" : "More tools"}><MoreHorizontal size={17} /></button>
      <button type="button" className={styles.insert} onClick={onBoardOpen}><Import size={15} />{ko ? "국면 삽입" : "Insert position"}</button>
    </div>
    {/* Folding tools must not destroy an in-flight upload or enable a second one. */}
    <div className={more ? styles.metadata : "hidden"}>
      <button type="button" className={styles.iconButton} disabled={source} title={ko ? "목록" : "List"} aria-label={ko ? "목록" : "List"} onClick={() => format("list")}><List size={16} /></button>
      <button type="button" className={styles.iconButton} disabled={source} aria-label={ko ? "수순 표기" : "Move notation"} onClick={() => format("code")}><Code2 size={16} /></button>
      <button type="button" className={styles.button} aria-pressed={source} onClick={() => { if (source) setBlocks(readBlocks(writeBlocks(blocks))); setSource(!source); }}>{source ? (ko ? "문단 편집" : "Blocks") : "Markdown"}</button>
      <ForumImageUploadButton {...uploadProps} onUploaded={appendImage} />
      {/* Removing the current thumbnail also cancels its pending replacement. */}
      <ForumImageUploadButton key={thumbnail} {...uploadProps} label={t("forum.thumbnail.upload")} onUploaded={setThumbnail} />
      {more && thumbnail && <>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={thumbnail} referrerPolicy="no-referrer" alt={t("forum.thumbnail.upload")} />
        <button type="button" className={styles.button} onClick={() => setThumbnail(null)}>{t("forum.thumbnail.remove")}</button>
      </>}
      <input value={paper.opening} aria-label={ko ? "오프닝" : "Opening"} placeholder={ko ? "오프닝" : "Opening"} maxLength={PAPER_LIMITS.opening} onChange={e => changePaper({ opening: e.target.value })} />
      <input value={paper.discussion} aria-label={ko ? "관련 토론" : "Related discussion"} placeholder={ko ? "관련 토론 · 게시글 링크" : "Board discussion URL"} onChange={e => changePaper({ discussion: e.target.value.replace(/^.*\/board\//, "").split(/[?#]/)[0] })} />
    </div>
    <textarea className={styles.titleInput} rows={1} maxLength={FORUM_TITLE_LIMIT} aria-label={t("forum.titleLabel")} placeholder={t("forum.titleLabel")} value={title}
      onChange={e => setTitle(e.target.value.replace(/[\r\n]+/g, " "))} onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); summary.current?.focus(); } }} />
    <label className={styles.abstract}><b>{ko ? "초록" : "Abstract"}</b><textarea ref={summary} rows={1} maxLength={2000} placeholder={ko ? "요약" : "Summary"} value={paper.abstract} onChange={e => changePaper({ abstract: e.target.value })} /></label>
    {source ? <textarea rows={12} aria-label="Markdown" maxLength={FORUM_BODY_LIMIT} value={writeBlocks(blocks)} onChange={e => setBlocks([paragraph(e.target.value)])} /> : <div className={styles.blocks} onKeyDown={e => {
      const i = active.current;
      if (e.nativeEvent.isComposing || fields.current.get(i) !== e.target) return;
      const block = blocks[i];
      if (e.key === "Enter" && !e.shiftKey && block.type === "heading") {
        e.preventDefault();
        if (blocks[i + 1]?.type !== "prose") setBlocks(blocks.toSpliced(i + 1, 0, paragraph()));
        focus(i + 1, 0);
      }
      if (e.key === "Backspace" && "text" in block && !block.text && blocks.length > 1) {
        e.preventDefault();
        remove(i);
      }
    }}>
      {blocks.map((block, i) => {
        if (block.type === "table") return <PaperTable key={i} rows={block.rows} index={i} setBlocks={setBlocks} onRemove={() => remove(i)} />;
        if (block.type === "reference") return <div key={i} className={styles.footnote}>
          <b>{block.label}</b><a target="_blank" rel="noopener noreferrer" href={block.url} className="text-chess-analysis underline">{readCaption(block.caption)}</a>
          <button type="button" className={styles.iconButton} aria-label={ko ? "참고문헌 편집" : "Edit reference"} onClick={() => setReference(i)}><PenLine size={15} /></button>
        </div>;
        const hint = block.type === "heading" ? (ko ? "소제목" : "Heading") : block.type === "quote" ? (ko ? "인용" : "Quote") : block.type === "footnote" ? `${ko ? "각주" : "Note"} ${block.number}` : t("forum.body");
        return <TextField key={i} index={i} block={block} hint={hint} activeRef={active} fieldsRef={fields} setBlocks={setBlocks} />;
      })}
    </div>}
    {move && <div className={styles.moveNote}>
      <b>{move}</b><textarea rows={1} ref={note} value={paper.notes[ply] ?? ""} aria-label={ko ? "수 주석" : "Move note"} placeholder={ko ? "주석" : "Note"} maxLength={PAPER_LIMITS.note} onChange={e => {
        const notes = { ...paper.notes };
        if (e.target.value) notes[ply] = e.target.value; else delete notes[ply];
        changePaper({ notes });
      }} />
      <button type="button" aria-label={ko ? "주석 편집" : "Edit note"} className={styles.iconButton} onClick={() => note.current?.focus()}><PenLine size={18} /></button>
    </div>}
    {reference !== undefined && <CommunityDialog title={ko ? "참고문헌" : "Reference"} onClose={() => setReference(undefined)}>
      <form onSubmit={e => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        const href = String(data.get("url")).replaceAll("(", "%28").replaceAll(")", "%29");
        setBlocks(blocks.toSpliced(reference, citation ? 1 : 0, {
          type: "reference", label: ko ? "참고문헌" : "Reference", url: href,
          caption: referenceCaption(String(data.get("publisher")).trim(), String(data.get("title")).trim()),
        }));
        setReference(undefined);
      }}>
        <label>{ko ? "자료명" : "Title"}<input name="title" defaultValue={citation?.title} pattern=".*\S.*" required /></label>
        <label>{ko ? "저자·발행처" : "Author or publisher"}<input name="publisher" defaultValue={citation?.publisher} /></label>
        <label>{ko ? "링크" : "URL"}<input type="url" name="url" defaultValue={citation?.url} pattern="https?://.+" required /></label>
        <footer>
          {citation && <button type="button" className={styles.button} onClick={() => { remove(reference); setReference(undefined); }}>{ko ? "제거" : "Remove"}</button>}
          <button type="button" className={styles.button} onClick={() => setReference(undefined)}>{t("settings.cancel")}</button>
          <button className={styles.primary}>{ko ? "적용" : "Apply"}</button>
        </footer>
      </form>
    </CommunityDialog>}
  </article>;
}
