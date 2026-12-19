"use client";

import { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { Activity, activitySize, type ActivityTab } from "./Activity";
import { getPublicUserProfile } from "./api";
import Collection from "./Collection";
import { ErrorMessage, Loading } from "./controls";
import styles from "./profile.module.css";

export default function PublicUserProfileView() {
  const { userId } = useParams<{ userId: string }>();
  const router = useRouter();
  const { t, language } = useTranslation();
  const [tab, setTab] = useState<ActivityTab>("posts");
  const [page, setPage] = useState(1);
  // Visitor preview must be identical for the owner and for signed-out readers.
  const { data: profile, isPending, error, refetch, isFetching } = useQuery({
    queryKey: ["visitor-profile", userId, tab, page],
    queryFn: ({ signal }) => getPublicUserProfile(userId, {
      posts_page: tab === "posts" ? page : 1,
      comments_page: tab === "comments" ? page : 1,
      posts_page_size: activitySize,
      comments_page_size: activitySize,
    }, signal),
    staleTime: 0,
    gcTime: 0,
    retry: false,
    placeholderData: (previous, query) => query?.queryKey[1] === userId ? previous : undefined,
  });

  return (
    <div className={styles.page}>
      <button type="button" className={styles.back} onClick={() => window.history.length > 1 ? router.back() : router.push("/forum")}>
        <ArrowLeft size={16} />{language === "ko" ? "뒤로" : "Back"}
      </button>
      {isPending ? <Loading /> : error || !profile ? (
        <ErrorMessage error={error} fallback={t("profilePublic.error.load")} retry={refetch} />
      ) : !profile.activity_visible ? (
        <section className={styles.empty}>
          <h1 className="text-2xl font-bold">{profile.display_name}</h1>
          <p>{t("profilePublic.privateDesc")}</p>
        </section>
      ) : (
        <>
          <h1 className="sr-only">{profile.display_name}</h1>
          <Collection key={`${profile.id}:${profile.collection_public}`} profile={profile} visitor onAccessLost={refetch} />
          <Activity tab={tab} onTab={(next) => { setTab(next); setPage(1); }}
            items={profile[tab]} page={page} total={tab === "posts" ? profile.posts_total : profile.comments_total}
            onPage={setPage} busy={isFetching} totals={{ posts: profile.posts_total, comments: profile.comments_total }} />
        </>
      )}
    </div>
  );
}
