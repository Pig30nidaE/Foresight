import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "@/shared/lib/i18n";
import { formatPostDateTime } from "@/shared/lib/formatLocaleDate";
import { forumPostHref } from "@/shared/lib/forumPostHref";
import { forumExcerpt } from "@/features/community/lib/forumPaper";
import { getMyComments, getMyPosts } from "./api";
import type { ProfileCommentItem, ProfilePostItem } from "./types";
import { ErrorMessage, Loading, Pager, profileToken } from "./controls";
import styles from "./profile.module.css";

export const activitySize = 5;
export type ActivityTab = "posts" | "comments";

type ActivityProps = {
  tab: ActivityTab;
  onTab: (tab: ActivityTab) => void;
  items: (ProfilePostItem | ProfileCommentItem)[];
  page: number;
  total: number;
  onPage: (page: number) => void;
  busy?: boolean;
  failure?: { error: Error; retry: () => void };
  totals?: { posts: number; comments: number };
};

export function Activity({ tab, onTab, items, page, total, onPage, busy, failure, totals }: ActivityProps) {
  const { language, t } = useTranslation();
  return (
    <section className="mt-8 border-t border-chess-border" aria-busy={busy}>
      <div className={`${styles.menu} mb-2 border-b border-chess-border`}>
        <button type="button" aria-pressed={tab === "posts"} onClick={() => onTab("posts")}>{t("profilePublic.tabPosts")} {totals?.posts}</button>
        <button type="button" aria-pressed={tab === "comments"} onClick={() => onTab("comments")}>{t("profilePublic.commentsTab")} {totals?.comments}</button>
      </div>
      {busy ? <Loading /> : failure ? <ErrorMessage {...failure} /> : items.length ? items.map((item) => {
        const comment = "post_id" in item;
        const preview = comment ? item.body : forumExcerpt(item.body_preview ?? "");
        const href = forumPostHref(comment ? { id: item.post_id, public_id: item.post_public_id, board_category: item.post_board_category } : item);
        return (
          <article key={item.id} className="border-b border-chess-border py-4">
            <Link href={href} className="font-bold text-chess-analysis">{comment ? item.post_title : item.title}</Link>
            {preview && <p className="my-1 whitespace-pre-wrap text-sm">{preview}</p>}
            <time className="text-xs text-chess-muted" dateTime={item.created_at}>{formatPostDateTime(item.created_at, language)}</time>
          </article>
        );
      }) : <p className="py-6 text-sm text-chess-muted">{t(tab === "posts" ? "profilePublic.emptyPosts" : "profilePublic.emptyComments")}</p>}
      {!failure && <Pager page={page} size={activitySize} total={total} onPage={onPage} busy={busy} />}
    </section>
  );
}

export default function MyActivity({ userId }: { userId: string }) {
  const [tab, setTab] = useState<ActivityTab>("posts");
  const [page, setPage] = useState(1);
  const activity = useQuery({
    queryKey: ["my-activity", userId, tab, page],
    staleTime: 0,
    queryFn: async ({ signal }) => {
      const token = await profileToken();
      return tab === "posts" ? getMyPosts(token, page, activitySize, { signal }) : getMyComments(token, page, activitySize, signal);
    },
  });
  return (
    <Activity tab={tab} page={page} items={activity.data?.items ?? []} total={activity.data?.total ?? 0} onPage={setPage}
      onTab={(next) => { setTab(next); setPage(1); }} busy={activity.isPending || (activity.isError && activity.isFetching)}
      failure={activity.isError ? { error: activity.error, retry: activity.refetch } : undefined} />
  );
}
