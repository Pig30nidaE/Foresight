"use client";

import { useState } from "react";
import Link from "next/link";
import { Film, Heart, MessageCircle } from "lucide-react";

import type { ForumPostItem } from "@/features/community/api";
import { AuthorNameLink } from "@/features/community/components/AuthorName";
import ForumPositionFigure from "@/features/community/components/ForumPositionFigure";
import ForumPostThumbnail from "@/features/community/components/ForumPostThumbnail";
import { forumExcerpt } from "@/features/community/lib/forumPaper";
import { formatPostDate } from "@/shared/lib/formatLocaleDate";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

export default function ForumIndexEntry({ post }: { post: ForumPostItem }) {
  const { t, language } = useTranslation();
  const [replay, setReplay] = useState(false);
  const href = forumPostHref(post);
  const excerpt = forumExcerpt(post.body_preview);

  return (
    <article className={styles.row}>
      <div className="min-w-0">
        <h2 className={styles.rowTitle}><Link href={href}>{post.title}</Link></h2>
        {excerpt && <p className="line-clamp-2">{excerpt}</p>}
        <div className={styles.byline}>
          <AuthorNameLink author={post.author} avatarSize={20} className="max-w-[13rem] font-semibold" />
          <time dateTime={post.created_at}>{formatPostDate(post.created_at, language)}</time>
          <span className={styles.counts}>
            <span aria-label={t("forum.aria.likes").replace("{n}", String(post.like_count))}><Heart size={13} aria-hidden />{post.like_count}</span>
            <span aria-label={t("forum.aria.comments").replace("{n}", String(post.comment_count))}><MessageCircle size={13} aria-hidden />{post.comment_count}</span>
          </span>
          {post.pgn_text && (
            <button type="button" className={`${styles.button} !p-0`} aria-expanded={replay} onClick={() => setReplay((open) => !open)}>
              <Film size={14} aria-hidden />{t("forum.replay.title")}
            </button>
          )}
        </div>
      </div>
      {(post.thumbnail_fen || post.thumbnail_image_url) && (
        <Link href={href} className={styles.rowThumb} aria-label={post.title}>
          <ForumPostThumbnail thumbnailFen={post.thumbnail_fen} thumbnailImageUrl={post.thumbnail_image_url} compactNotation nonInteractive paper />
        </Link>
      )}
      {replay && <div className={styles.rowReplay}><ForumPositionFigure fen={post.thumbnail_fen} pgn={post.pgn_text} /></div>}
    </article>
  );
}
