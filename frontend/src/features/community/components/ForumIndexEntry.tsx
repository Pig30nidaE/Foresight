"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { ChevronRight, Film, Heart, MessageSquare } from "lucide-react";
import type { ForumPostItem, PaperKind } from "../api";
import { AuthorNameLink } from "./AuthorName";
import CommunityLoading from "./CommunityLoading";
import ForumPostThumbnail from "./ForumPostThumbnail";
import { forumExcerpt, label, shortDate } from "../lib/forumPaper";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

const ForumPositionFigure = dynamic(() => import("./ForumPositionFigure"), { loading: CommunityLoading });

export function PaperBadge({ kind = "research" }: { kind?: PaperKind }) {
  const { language } = useTranslation();
  return <span className={styles.badge} data-kind={kind}>{label(kind, language === "ko")}</span>;
}

export default function ForumIndexEntry({ post }: { post: ForumPostItem }) {
  const { t, language } = useTranslation();
  const [replay, setReplay] = useState(false);
  const href = forumPostHref(post);
  const excerpt = forumExcerpt(post.paper?.abstract || post.body_preview);
  return (
    <article className={styles.row}>
      {(post.thumbnail_fen || post.thumbnail_image_url) && <div className={styles.rowThumb}>
        <ForumPostThumbnail thumbnailFen={post.thumbnail_fen} thumbnailImageUrl={post.thumbnail_image_url} />
      </div>}
      <div className="min-w-0 flex-1">
        <div className={styles.byline}>
          <PaperBadge kind={post.paper?.kind} />
          {post.paper?.topic && <span>{label(post.paper.topic, language === "ko")}</span>}
          <i aria-hidden />
          <AuthorNameLink author={post.author} avatarSize={0} className="relative max-w-40" />
          <time dateTime={post.created_at}>{shortDate(post.created_at)}</time>
          {post.like_count > 0 && <span className={styles.count}><Heart size={12} aria-label={t("forum.aria.likes").replace("{n}", String(post.like_count))} />{post.like_count}</span>}
          {post.comment_count > 0 && <span className={styles.count}><MessageSquare size={12} aria-label={t("forum.aria.comments").replace("{n}", String(post.comment_count))} />{post.comment_count}</span>}
          {post.pgn_text && <button type="button" className="relative p-1" title={t("forum.replay.title")} aria-label={t("forum.replay.title")} aria-expanded={replay} onClick={() => setReplay(!replay)}><Film size={14} aria-hidden /></button>}
        </div>
        <h2><Link href={href}>{post.title}</Link></h2>
        {excerpt && <p>{excerpt}</p>}
      </div>
      <ChevronRight size={17} strokeWidth={3} aria-hidden />
      {replay && <div className={styles.rowReplay}><ForumPositionFigure published fen={post.thumbnail_fen} pgn={post.pgn_text} paper={post.paper} /></div>}
    </article>
  );
}
