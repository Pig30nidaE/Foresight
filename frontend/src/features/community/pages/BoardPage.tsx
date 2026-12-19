"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, Heart, PenLine } from "lucide-react";
import { getBoardPosts, getForumPosts, type ForumPostItem } from "../api";
import { AuthorNameLink } from "../components/AuthorName";
import { FeedSearch, FeedSort, PostFeed, useCommunityFeed } from "../components/CommunityFeed";
import ForumPostThumbnail from "../components/ForumPostThumbnail";
import CommunityLoading from "../components/CommunityLoading";
import { categories, label, shortDate } from "../lib/forumPaper";
import { useTranslation } from "@/shared/lib/i18n";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import styles from "../components/forum-paper.module.css";

const ComposePage = dynamic(() => import("./ComposePage"), { loading: CommunityLoading });

function PostListRow({ post }: { post: ForumPostItem }) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const kind = post.board_category ?? "free";
  const official = kind === "notice" || kind === "patch";
  const count = post.comment_count;
  return (
    <article className={styles.boardRow} data-kind={kind}>
      <span className={official ? "text-chess-accent" : undefined}>{kind === "free" && ko ? "자유" : label(kind, ko)}</span>
      <h2><Link href={forumPostHref(post)}>{post.title}</Link></h2>
      <span className={kind === "question" ? "text-chess-analysis" : undefined}>
        {kind === "question" ? (count ? `${ko ? "답변" : "Answers"} ${count}` : ko ? "답변 대기" : "Unanswered")
          : kind === "notice" ? (ko ? "운영 공지" : "Official") : `${t("forum.comments")} ${count}`}
        {post.like_count > 0 && <span className="ml-2 inline-flex items-center gap-0.5"><Heart size={12} aria-label={t("forum.aria.likes").replace("{n}", String(post.like_count))} />{post.like_count}</span>}
      </span>
      <AuthorNameLink author={post.author} avatarSize={0} className="relative hover:underline" />
      <time dateTime={post.created_at}>{shortDate(post.created_at)}</time>
    </article>
  );
}

function RecommendedArticle() {
  const { language } = useTranslation();
  const ko = language === "ko";
  const { data } = useQuery({
    queryKey: ["community", "forum", "recommendation"],
    queryFn: ({ signal }) => getForumPosts({ limit: 1, sort: "likes" }, signal),
    staleTime: 60_000,
  });
  const post = data?.items[0];
  if (!post) return null;
  return (
    <aside className={styles.recommended}>
      <Link href={forumPostHref(post)}>
        <h2>{ko ? "포럼 추천 글" : "Featured in Forum"}</h2>
        {(post.thumbnail_fen || post.thumbnail_image_url) && <div className="relative aspect-square w-full">
          <ForumPostThumbnail thumbnailFen={post.thumbnail_fen} thumbnailImageUrl={post.thumbnail_image_url} />
        </div>}
        <h3>{post.title}</h3>
        <span><BookOpen size={15} aria-hidden />{ko ? "연구 읽기" : "Read article"}</span>
      </Link>
    </aside>
  );
}

function BoardIndex() {
  const params = useSearchParams();
  const active = categories.find(value => value === params.get("category"));
  const listing = useCommunityFeed(true, active);
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const pins = useQuery({
    queryKey: ["community", "board", "pinned"],
    queryFn: ({ signal }) => getBoardPosts({ kind: "notice", limit: 5, sort: "new" }, signal),
    enabled: active === "free" && !listing.search,
  });
  return (
    <section className={styles.boardIndex}>
      <header className={styles.tools}>
        <h1>{t("nav.board")}</h1>
        <FeedSearch listing={listing} />
        <Link className={styles.primary} href={`/board?compose=1${active ? `&category=${active}` : ""}`}><PenLine size={16} aria-hidden />{t("board.write.open")}</Link>
      </header>
      <div className={styles.boardColumns}>
        <div className="min-w-0">
          <nav className={styles.boardTabs} aria-label={t("nav.board")}>
            <div>
              <Link href="/board" aria-current={!active ? "page" : undefined}>{ko ? "전체" : "All"}</Link>
              {categories.map(key => <Link key={key} href={`/board?category=${key}`} aria-current={active === key ? "page" : undefined}>{label(key, ko)}</Link>)}
            </div>
            <FeedSort listing={listing} />
          </nav>
          {active === "free" && !listing.search && pins.data?.items.map(post => <PostListRow key={post.id} post={post} />)}
          <PostFeed listing={listing}>{post => <PostListRow key={post.id} post={post} />}</PostFeed>
        </div>
        <RecommendedArticle />
      </div>
    </section>
  );
}

export default function BoardPage() {
  const params = useSearchParams();
  return params.get("compose") === "1" ? <ComposePage board key={params.toString()} /> : <BoardIndex />;
}
