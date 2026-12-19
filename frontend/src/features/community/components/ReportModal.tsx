"use client";

import { useState } from "react";
import { useTranslation } from "@/shared/lib/i18n";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import CommunityDialog from "./CommunityDialog";
import styles from "./forum-paper.module.css";

type Props = { title: string; onClose: () => void; onSubmit: (reason: string) => Promise<void> };

export function ReportModal({ title, onClose, onSubmit }: Props) {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const close = () => { if (!busy) onClose(); };
  return <CommunityDialog title={title} onClose={close}>
    <form onSubmit={async e => {
      e.preventDefault();
      const data = new FormData(e.currentTarget);
      const reason = [data.get("category"), String(data.get("reason")).trim()].filter(Boolean).join(": ");
      if (reason.length < 5) { setError(t("forum.report.reasonMin")); return; }
      if (reason.length > 500) { setError(ko ? "신고 사유는 500자까지 입력할 수 있습니다." : "Use at most 500 characters."); return; }
      setBusy(true);
      try { await onSubmit(reason); onClose(); }
      catch (err) { setError(apiErrorDetail(err)); setBusy(false); }
    }}>
      <label>{ko ? "신고 사유" : "Reason"}
        <select name="category">
          <option value="">{ko ? "직접 입력" : "Other"}</option>
          <option>{ko ? "스팸·광고" : "Spam or advertising"}</option>
          <option>{ko ? "욕설·괴롭힘" : "Abuse or harassment"}</option>
          <option>{ko ? "부적절한 내용" : "Inappropriate content"}</option>
        </select>
      </label>
      <textarea name="reason" rows={4} maxLength={500} aria-label={t("forum.report.placeholder")} placeholder={ko ? "덧붙일 내용이 있으면 적어 주세요." : "Add details here."} />
      <p className="text-sm text-chess-muted">{ko ? "작성자에게 신고자의 정보는 공개되지 않습니다." : "The author will not see who reported this."}</p>
      {error && <p role="alert" className={styles.error}>{error}</p>}
      <footer>
        <button type="button" disabled={busy} className={styles.button} onClick={close}>{t("settings.cancel")}</button>
        <button type="submit" disabled={busy} className={styles.primary}>{t(busy ? "forum.report.submitting" : "forum.report.submit")}</button>
      </footer>
    </form>
  </CommunityDialog>;
}
