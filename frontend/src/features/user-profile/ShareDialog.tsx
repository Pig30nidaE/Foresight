"use client";

import Link from "next/link";
import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "@/shared/lib/i18n";
import { ProfileDialog } from "./controls";
import styles from "./profile.module.css";

export default function ShareDialog({ href, title, onClose, editHref }: {
  href: string;
  title: string;
  onClose: () => void;
  editHref?: string;
}) {
  const ko = useTranslation().language === "ko";
  const [forum, setForum] = useState(false);
  const [copied, setCopied] = useState<boolean | null>(null);
  const url = new URL(href, window.location.origin).href;

  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <ProfileDialog title={ko ? "공유·발행" : "Share & publish"} onClose={onClose}>
      <div className={styles.menu}>
        <button type="button" onClick={() => setForum(false)} aria-pressed={!forum}>{ko ? "링크 공유" : "Share link"}</button>
        <button type="button" onClick={() => setForum(true)} aria-pressed={forum}>{ko ? "포럼 발행" : "Forum publication"}</button>
      </div>
      <h3 className="text-lg font-bold">{title}</h3>
      <p className="my-3 text-chess-muted">{ko ? "포럼에 공개된 글입니다." : "Published in the forum."}</p>
      {!forum && <input aria-label={ko ? "공유 링크" : "Share link"} readOnly onFocus={(e) => e.target.select()} value={url} className="w-full font-medium text-chess-analysis" />}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
        <button className="px-3 py-2" onClick={onClose}>{ko ? "닫기" : "Close"}</button>
        {forum ? (
          <Link className={styles.primary} href={editHref ?? href} onClick={onClose}>
            <ExternalLink size={16} />{editHref ? (ko ? "원고 편집" : "Edit article") : (ko ? "글 보기" : "Read article")}
          </Link>
        ) : (
          <button className={styles.primary} onClick={copy}><Copy size={16} />{ko ? "링크 복사" : "Copy link"}</button>
        )}
      </div>
      {!forum && copied !== null && <p className="mt-2 text-sm" role="status">{copied ? (ko ? "복사했습니다." : "Link copied.") : (ko ? "위 링크를 선택해 직접 복사해 주세요." : "Select the link above to copy it manually.")}</p>}
    </ProfileDialog>
  );
}
