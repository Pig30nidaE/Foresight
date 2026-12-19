"use client";

import { isAxiosError } from "axios";
import Link from "next/link";
import { FormEvent, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "next-auth/react";

import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { disposeAnalysisQueueForUserKey } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { Loading, profileToken } from "../controls";
import { WithdrawalComplete } from "../WithdrawalBoundary";
import styles from "../profile.module.css";
import { useTranslation } from "@/shared/lib/i18n";
import { withdrawMyAccount, type WithdrawReasonCode } from "@/features/user-profile/api";

const WITHDRAW_REASON_OPTIONS: ReadonlyArray<{
  value: WithdrawReasonCode;
  labelKey:
    | "mypage.withdraw.reason.privacyConcern"
    | "mypage.withdraw.reason.lowUsage"
    | "mypage.withdraw.reason.serviceQuality"
    | "mypage.withdraw.reason.bugsOrPerformance"
    | "mypage.withdraw.reason.movingToOtherService"
    | "mypage.withdraw.reason.other";
}> = [
  { value: "low_usage", labelKey: "mypage.withdraw.reason.lowUsage" },
  { value: "service_quality", labelKey: "mypage.withdraw.reason.serviceQuality" },
  { value: "bugs_or_performance", labelKey: "mypage.withdraw.reason.bugsOrPerformance" },
  { value: "moving_to_other_service", labelKey: "mypage.withdraw.reason.movingToOtherService" },
  { value: "other", labelKey: "mypage.withdraw.reason.other" },
  { value: "privacy_concern", labelKey: "mypage.withdraw.reason.privacyConcern" },
];

export default function WithdrawSurveyPage() {
  const router = useRouter();
  const { data: session, status } = useSession();
  const { t } = useTranslation();
  const [withdrawReason, setWithdrawReason] = useState<WithdrawReasonCode>("low_usage");
  const [withdrawBusy, setWithdrawBusy] = useState(false);
  const [withdrawFeedback, setWithdrawFeedback] = useState("");
  const complete = useContext(WithdrawalComplete);
  const [error, setError] = useState<{ message: string; reauthenticate: boolean } | null>(null);

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace("/api/auth/signin?callbackUrl=%2Fpost-login");
    }
  }, [status, router]);

  const onWithdrawAccount = async (e: FormEvent) => {
    e.preventDefault();
    if (!complete || withdrawBusy || !window.confirm(t("mypage.withdraw.confirm"))) {
      return;
    }

    setWithdrawBusy(true);
    setError(null);
    try {
      const token = await profileToken();
      await withdrawMyAccount(token, {
        reason_code: withdrawReason,
        additional_feedback: withdrawFeedback.trim() || null,
      });
      const key = sessionUserKey(session);
      if (key) disposeAnalysisQueueForUserKey(key, { forget: true });
      complete();
    } catch (error) {
      const detail = isAxiosError(error) && error.response?.data?.detail;
      const reauthenticate = detail?.code === "RECENT_AUTH_REQUIRED";
      setError({
        reauthenticate,
        message: reauthenticate ? t("mypage.withdraw.reauthenticate") : detail ? apiErrorDetail(error) : t("mypage.error.withdraw"),
      });
      setWithdrawBusy(false);
    }
  };

  if (status !== "authenticated" || !complete) return <Loading />;
  return (
    <section className={`${styles.page} mx-auto max-w-xl space-y-6 pt-12`}>
      <div className="space-y-4">
        <h1 className="border-b border-chess-primary pb-3 text-2xl font-bold">{t("mypage.withdraw.title")}</h1>
        <p className="text-sm text-chess-muted">{t("mypage.withdraw.desc")}</p>
      </div>

      {error && (
        <p role="alert" className="text-sm text-chess-accent">
          {error.message}{" "}
          {error.reauthenticate && <a className="font-bold underline" href="/auth/signin?callbackUrl=%2Fmypage%2Fwithdraw">{t("auth.error.signInAgain")}</a>}
        </p>
      )}
      <form onSubmit={onWithdrawAccount} className="space-y-3">
        <label htmlFor="withdraw-reason" className="block text-sm font-medium">{t("mypage.withdraw.reasonLabel")}</label>
        <select
          id="withdraw-reason"
          className={styles.field}
          value={withdrawReason}
          onChange={(e) => setWithdrawReason(e.target.value as WithdrawReasonCode)}
          disabled={withdrawBusy}
        >
          {WITHDRAW_REASON_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {t(option.labelKey)}
            </option>
          ))}
        </select>

        <label htmlFor="withdraw-feedback" className="mt-3 block text-sm font-medium">
          {t("mypage.withdraw.additionalFeedbackLabel")}
        </label>
        <textarea
          id="withdraw-feedback"
          rows={4}
          maxLength={2000}
          value={withdrawFeedback}
          onChange={(e) => setWithdrawFeedback(e.target.value)}
          disabled={withdrawBusy}
          placeholder={t("mypage.withdraw.additionalFeedbackPlaceholder")}
          className={`${styles.field} resize-y`}
        />

        <div className="flex items-center gap-2">
          <button
            type="submit"
            disabled={withdrawBusy}
            className={`${styles.action} px-4`}
          >
            {withdrawBusy ? t("mypage.withdraw.processing") : t("mypage.withdraw.button")}
          </button>
          <Link
            href="/mypage?tab=account"
            className={styles.secondary}
          >
            {t("mypage.withdraw.cancel")}
          </Link>
        </div>
      </form>
    </section>
  );
}
