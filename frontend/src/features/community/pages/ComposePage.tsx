"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { loadTransfer } from "@/shared/lib/accountStorage";
import { useTranslation } from "@/shared/lib/i18n";
import { getMyStudy } from "@/features/lab/analysis/studies";
import { getArticleDraft, getSharedDraft } from "../api";
import { startArticle } from "../lib/manuscript";
import { useCommunityAccount } from "../lib/useCommunityAccount";
import ArticleSpread from "../components/ArticleSpread";
import PostComposer from "../components/PostComposer";
import styles from "../components/forum-paper.module.css";

export function SharedArticle({ token }: { token: string }) {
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
    {error ? <p className={styles.error} role="alert">{t("forum.error.loadPost")}</p> : data ? <ArticleSpread article={data.draft} author={data.author} /> : <p role="status" className={styles.status}>{t("forum.loadingShort")}</p>}
  </>;
}

export default function ComposePage({ board }: { board: boolean }) {
  const params = useSearchParams();
  const { t, language } = useTranslation();
  const { identity, status, requireToken } = useCommunityAccount();
  const draft = !board ? params.get("draft") : null;
  const study = params.get("study");
  const lab = params.get("lab");
  const resume = !board ? params.get("resume") : null;
  const pgn = params.get("pgn") || undefined;
  const fen = params.get("fen") || undefined;
  const { data, error } = useQuery({
    queryKey: ["community", "compose", draft || study ? identity : null, draft, study, lab, resume, fen, pgn, params.get("ply")],
    enabled: status !== "loading", gcTime: 0, staleTime: Infinity, retry: false,
    queryFn: async context => {
      const id = draft || study;
      if (id) {
        // Only network reads can be canceled and retried. Transfers below are single-use.
        const { signal } = context;
        const token = await requireToken();
        if (draft) return getArticleDraft(token, draft, signal);
        return { draft: startArticle(await getMyStudy(token, id, signal)), revision: undefined };
      }
      if (lab || resume) {
        const value = loadTransfer(lab ? "compose" : "login", status === "authenticated" ? identity : null, lab || resume!);
        if (!value) throw new Error(language === "ko" ? "저장한 원고를 찾을 수 없습니다." : "This transfer has expired.");
        const article = lab ? startArticle(JSON.parse(value)) : JSON.parse(value);
        return { draft: article, revision: undefined };
      }
      const ply = params.get("ply");
      const article = startArticle({ fen, pgn, ply: ply && /^\d+$/.test(ply) ? Math.min(10000, Number(ply)) : undefined });
      return { draft: article, revision: undefined };
    },
  });
  if (error) return <div className={styles.status}><span role="alert" className={styles.error}>{apiErrorDetail(error)}</span><Link href={board ? "/board" : "/forum"}>{t("settings.cancel")}</Link></div>;
  if (!data) return <p role="status" className={styles.status}>{t("forum.loadingShort")}</p>;
  return <PostComposer board={board} initial={data.draft} initialRevision={data.revision} />;
}
