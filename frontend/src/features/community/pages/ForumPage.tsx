"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Folder, PenLine } from "lucide-react";
import CommunityPageHeader from "@/shared/components/layout/CommunityPageHeader";
import { useTranslation } from "@/shared/lib/i18n";
import { FeedSearch, FeedSort, PostFeed, useCommunityFeed } from "../components/CommunityFeed";
import ForumIndexEntry from "../components/ForumIndexEntry";
import { articleKinds, label, topics } from "../lib/forumPaper";
import { getSharedDraft, type PaperKind, type PaperTopic } from "../api";
import CommunityLoading from "../components/CommunityLoading";
import styles from "../components/forum-paper.module.css";

const ComposePage = dynamic(() => import("./ComposePage"), { loading: CommunityLoading });
const ArticleSpread = dynamic(() => import("../components/ArticleSpread"), { loading: CommunityLoading });

function SharedArticle({ token }: { token: string }) {
  const { t, language } = useTranslation();
  const { status } = useSession();
  const { data, error } = useQuery({
    queryKey: ["community", "shared", token],
    enabled: status !== "loading",
    queryFn: ({ signal }) => getSharedDraft(token, signal),
    // A link can be revoked while the reader has this tab in the background.
    staleTime: 0, gcTime: 0, retry: false,
  });
  return <>
    <div className={styles.bar}><Link href="/forum" className={styles.button}><ArrowLeft size={15} />{language === "ko" ? "목록" : "List"}</Link></div>
    {error ? <p className={styles.error} role="alert">{t("forum.error.loadPost")}</p> : data ? <ArticleSpread article={data.draft} author={data.author} /> : <CommunityLoading />}
  </>;
}

function ForumIndex() {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const [kind, setKind] = useState<PaperKind>();
  const [topic, setTopic] = useState<PaperTopic>();
  const listing = useCommunityFeed(false, kind, topic);
  const count = (key: string) => <span>{listing.counts ? listing.counts[key] ?? 0 : ""}</span>;
  return (
    <>
      <CommunityPageHeader variant="forum" />
      <div className={styles.forumIndex}>
        <aside className={styles.sidebar}>
          <div>
            <h2>{ko ? "글 유형" : "Article type"}</h2>
            <button type="button" aria-pressed={!kind && !topic} onClick={() => { setKind(undefined); setTopic(undefined); }}>{ko ? "전체 글" : "All articles"}{count("all")}</button>
            {articleKinds.map(key => <button type="button" key={key} aria-pressed={kind === key} onClick={() => setKind(kind === key ? undefined : key)}>{label(key, ko)}{count(key)}</button>)}
          </div>
          <div>
            <h2>{ko ? "주제" : "Topic"}</h2>
            {topics.map(key => <button type="button" key={key} aria-pressed={topic === key} onClick={() => setTopic(topic === key ? undefined : key)}>{label(key, ko)}{count(key)}</button>)}
          </div>
        </aside>
        <section className="min-w-0" aria-label={t("nav.forum")}>
          <header className={styles.tools}>
            <FeedSearch listing={listing} />
            <FeedSort listing={listing} />
            <Link href="/mypage?tab=studies" className={styles.button}><Folder size={15} aria-hidden />{ko ? "내 연구" : "My studies"}</Link>
            <Link href="/forum?compose=1" className={styles.primary}><PenLine size={16} aria-hidden />{t("board.write.open")}</Link>
          </header>
          <PostFeed listing={listing}>{post => <ForumIndexEntry key={post.id} post={post} />}</PostFeed>
        </section>
      </div>
    </>
  );
}

export default function ForumPage() {
  const params = useSearchParams();
  const token = params.get("shared");
  if (token) return <SharedArticle token={token} />;
  return params.get("compose") === "1" ? <ComposePage board={false} key={params.toString()} /> : <ForumIndex />;
}
