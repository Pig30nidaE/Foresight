import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Ellipsis, FilePlus2, FileText, Import, Pencil, Search, Share2, Trash2 } from "lucide-react";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import { useTranslation } from "@/shared/lib/i18n";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import { deleteSavedArticle } from "@/features/community/api";
import { refreshSavedArticles } from "@/features/community/lib/refreshPublishedPosts";
import { fromFen } from "@/features/lab/analysis/game";
import type { Study } from "@/features/lab/analysis/studies";
import ImportDialog from "@/features/lab/analysis/ImportDialog";
import { resumeAnalysisHref } from "@/features/lab/analysis/Transfer";
import { ErrorMessage, Loading, profileToken, shortDate } from "./controls";
import ShareDialog from "./ShareDialog";
import StudyManager from "./StudyManager";
import { useStudies, type Entry, type Shelf } from "./useStudies";
import styles from "./studies.module.css";
import ui from "./profile.module.css";

const shelves: Shelf[] = ["all", "draft", "private", "public", "bookmark"];
const labels = {
  ko: { all: "전체", draft: "작성 중", private: "비공개", public: "공개", bookmark: "저장한 글" },
  en: { all: "All", draft: "Drafts", private: "Private", public: "Public", bookmark: "Saved" },
};

function StudyCard({ entry, onManage }: { entry: Entry; onManage: (study: Study) => void }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const remove = useMutation({
    mutationFn: async () => deleteSavedArticle(await profileToken(), entry.data.id,
      entry.kind === "draft" ? entry.data.updated_at : undefined),
    onSettled: () => refreshSavedArticles(client),
  });
  const { kind, data } = entry;
  const status = labels[language][kind];
  const date = kind === "public" ? data.created_at : data.updated_at;
  const article = kind === "private" ? null : data;
  const fen = kind === "private" ? data.fen : data.thumbnail_fen ?? data.fen_initial;
  const opening = kind === "private" ? data.opening : data.paper?.opening;
  const title = data.title || (ko ? "제목 없는 연구" : "Untitled study");
  const href = kind === "private" ? `/lab/analysis?study=${encodeURIComponent(data.id)}`
    : kind === "public" ? forumPostHref(data)
    : kind === "draft" ? `/forum?compose=1&draft=${encodeURIComponent(data.id)}`
    : data.post_public_id ? `/forum/${encodeURIComponent(data.post_public_id)}` : null;
  const manage = ko ? "연구 관리" : "Manage study";
  const share = ko ? "공유·발행" : "Share & publish";
  const deleteLabel = kind === "draft" ? (ko ? "임시 저장 글 삭제" : "Delete draft") : (ko ? "저장 취소" : "Remove bookmark");
  return (
    <article className={styles.card} data-kind={kind}>
      <div className={styles.cover}>
        {article?.thumbnail_image_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={article.thumbnail_image_url} alt="" loading="lazy" className="size-full object-cover" />
        ) : fen ? <PositionThumbnail fen={fen} className="w-full" /> : <FileText aria-hidden size={42} />}
      </div>
      <div className={styles.info}>
        <header><b>{status}</b><time dateTime={date}>{shortDate(date)}</time></header>
        <div>
          <h3>
            {kind === "private" ? <button type="button" onClick={() => onManage(data)} aria-haspopup="dialog">{title}</button>
              : href ? <Link href={href}>{title}</Link> : title}
          </h3>
          {opening && <p>{opening}</p>}
        </div>
        <footer>
          {kind === "private" && <>
            <span>{ko ? `변화도 ${data.variation_count}개　/　주석 ${data.annotation_count}개` : `${data.variation_count} variations · ${data.annotation_count} notes`}</span>
            <button className={ui.icon} aria-label={manage} aria-haspopup="dialog" title={manage} onClick={() => onManage(data)}><Ellipsis size={18} /></button>
          </>}
          {kind === "public" && <>
            <span>{data.paper?.ply != null ? `${data.paper.ply} ${ko ? "플라이" : "plies"}` : (ko ? "포럼" : "Forum")}</span>
            <button className={ui.icon} aria-label={share} title={share} aria-haspopup="dialog" onClick={() => setOpen(true)}><Share2 size={17} /></button>
          </>}
          {(kind === "draft" || kind === "bookmark") && <>
            <button className={ui.icon} disabled={remove.isPending} aria-label={deleteLabel} title={deleteLabel} onClick={() => {
              if (window.confirm(`${title} · ${deleteLabel}?`)) remove.mutate();
            }}><Trash2 size={15} /></button>
            <div className="ml-auto flex items-center">
              {kind === "draft" && <Link href={`${href}&share=1`} className={ui.icon} aria-label={share} title={share}><Share2 size={17} /></Link>}
              {href && <Link href={href} className={ui.icon} aria-label={kind === "draft" ? (ko ? "원고 편집" : "Edit draft") : (ko ? "글 보기" : "Read article")}>{kind === "draft" ? <Pencil size={17} /> : <BookOpen size={17} />}</Link>}
            </div>
          </>}
        </footer>
        <ErrorMessage error={remove.error} fallback={kind === "draft"
          ? ko ? "원고 삭제 여부를 확인하지 못했습니다." : "Could not confirm draft deletion."
          : ko ? "저장 취소 여부를 확인하지 못했습니다." : "Could not confirm bookmark removal."} />
      </div>
      {open && kind === "public" && href && <ShareDialog title={title} href={href} editHref={`${href}?edit=1`} onClose={() => setOpen(false)} />}
    </article>
  );
}

function ShelfList({ userId }: { userId: string }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const [view, setView] = useState<{ shelf: Shelf; query: string; limit: number }>({ shelf: "all", query: "", limit: 4 });
  // Keep the opened revision and unsaved title even if a refresh removes its card.
  const [managed, setManaged] = useState<Study>();
  const { shelf, query, limit } = view;
  const list = useStudies(userId, query, shelf, limit);
  const total = list.counts[shelf];
  async function showMore() {
    const next = await list.loadMore();
    setView(current => current === view ? { ...current, limit: next } : current);
  }
  const search = ko ? "연구 제목, 오프닝" : "Study title, opening";
  return (
    <>
      <div className={styles.filters}>
        <div className={ui.menu}>
          {shelves.map((id) => (
            <button type="button" key={id} aria-pressed={shelf === id} onClick={() => setView({ shelf: id, query, limit: 4 })}>
              {labels[language][id]} {list.counts[id]}
            </button>
          ))}
        </div>
        <form className={styles.search} onSubmit={(event) => {
          event.preventDefault();
          setView({ shelf, query: String(new FormData(event.currentTarget).get("q")).trim(), limit: 4 });
        }}>
          <input type="search" name="q" maxLength={100} placeholder={search} aria-label={search} onChange={(e) => {
            if (!e.target.value && query) setView({ shelf, query: "", limit: 4 });
          }} />
          <button type="submit" aria-label={ko ? "검색" : "Search"} className={ui.icon}><Search size={19} /></button>
        </form>
      </div>
      <ErrorMessage error={list.error} retry={list.fetching ? undefined : list.retry ?? showMore} />
      {list.pending ? <Loading /> : list.entries.length ? (
        <div className={styles.grid}>
          {list.entries.map((entry) => <StudyCard key={`${entry.kind}:${entry.data.id}`} entry={entry} onManage={setManaged} />)}
        </div>
      ) : !list.error && <div className={ui.empty}>
        {query ? (ko ? "검색 결과가 없습니다." : "No results.") : (ko ? "아직 보관된 연구가 없습니다." : "No studies here yet.")}
        <Link href={shelf === "bookmark" ? "/forum" : shelf === "private" ? "/lab/analysis" : "/forum?compose=1"}>
          {shelf === "bookmark" ? (ko ? "포럼 보기" : "Browse forum") : (ko ? "새 연구" : "New study")}
        </Link>
      </div>}
      {managed && <StudyManager study={managed} userId={userId} onClose={() => setManaged(undefined)} />}
      {total !== undefined && list.entries.length < total && !list.pending && !list.error && (
        <div className="mt-5 text-center">
          <button type="button" className={ui.secondary} disabled={list.fetching} onClick={showMore}>
            {ko ? "더 보기" : "Load more"}　{list.entries.length} / {total}
          </button>
        </div>
      )}
    </>
  );
}

export default function Studies({ userId }: { userId: string }) {
  const { data: session } = useSession();
  const ko = useTranslation().language === "ko";
  const router = useRouter();
  const [importing, setImporting] = useState(false);
  const importTitle = ko ? "분석에서 가져오기" : "Import for analysis";
  const publicTitle = ko ? "공개 연구 보기" : "Browse published studies";
  const create = ko ? "새 연구" : "New study";
  return (
    <section className="pt-8">
      <header className="mb-4 flex min-h-14 items-center justify-between gap-2">
        <h2 className="text-2xl font-bold tracking-tight sm:text-[35px]">{ko ? "내 연구" : "My studies"}</h2>
        <div className="flex items-center gap-3 sm:gap-5">
          <button className={ui.icon} aria-label={importTitle} title={importTitle} aria-haspopup="dialog" onClick={() => setImporting(true)}><Import size={19} /></button>
          <Link href="/forum" className={ui.icon} aria-label={publicTitle} title={publicTitle}><BookOpen size={20} /></Link>
          <Link href="/forum?compose=1" className={ui.action} aria-label={create} title={create}><FilePlus2 size={19} /></Link>
        </div>
      </header>
      <ShelfList key={userId} userId={userId} />
      {importing && <ImportDialog game={fromFen()} onClose={() => setImporting(false)} onChange={(analysis) => {
        router.push(resumeAnalysisHref(analysis, sessionUserKey(session)));
        setImporting(false);
      }} />}
    </section>
  );
}
