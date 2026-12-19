"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, MessageSquare } from "lucide-react";
import { getForumPostDetail } from "../api";
import { useTranslation } from "@/shared/lib/i18n";
import { formatPostDate } from "@/shared/lib/formatLocaleDate";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import type { Manuscript } from "../lib/manuscript";
import { label } from "../lib/forumPaper";
import { AuthorNameLink } from "./AuthorName";
import { PaperBadge } from "./ForumIndexEntry";
import ForumPositionFigure from "./ForumPositionFigure";
import MarkdownBody from "./MarkdownBody";
import styles from "./forum-paper.module.css";

function RelatedDiscussion({ id }: { id: string }) {
  const { language, t } = useTranslation();
  const { data, error } = useQuery({
    queryKey: ["community", "related", id],
    queryFn: ({ signal }) => getForumPostDetail(id, signal),
    staleTime: 0, gcTime: 0, retry: false,
  });
  if (error || !data?.board_category) return null;
  return <Link href={forumPostHref(data)} className={styles.related}>
    <MessageSquare size={17} aria-hidden />{data.title}
    <span>{data.board_category === "question" ? (language === "ko" ? "답변" : "Answers") : t("forum.comments")} {data.comment_count}</span>
    <ChevronRight size={15} aria-hidden />
  </Link>;
}

export default function ArticleSpread({ article, author }: { article: Manuscript; author?: string }) {
  const { language } = useTranslation();
  const ko = language === "ko";
  const { paper } = article;
  return <div className={styles.spread}>
    <article className={styles.paper}>
      {!("id" in article) && <div className={`${styles.byline} ${styles.previewLine}`}>
        <PaperBadge kind={paper?.kind} /><b>{author}</b>{paper?.topic && label(paper.topic, ko)}
      </div>}
      <h1 className={styles.headline}>{article.title}</h1>
      {"id" in article && <div className={styles.byline}>
        <AuthorNameLink author={article.author} avatarSize={0} /><i aria-hidden />
        <time dateTime={article.created_at}>{formatPostDate(article.created_at, language)}</time>{paper?.opening}
      </div>}
      {paper?.abstract && <div className={styles.abstract}><b>{ko ? "초록" : "Abstract"}</b>{paper.abstract}</div>}
      <MarkdownBody paper className={!paper?.abstract ? "mt-5" : undefined}>{article.body}</MarkdownBody>
      {paper?.discussion && <RelatedDiscussion id={paper.discussion} />}
    </article>
    <ForumPositionFigure published={"id" in article} fen={article.fen_initial} pgn={article.pgn_text} annotations={article.board_annotations} paper={paper} />
  </div>;
}
