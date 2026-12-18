import { useEffect, useRef, type KeyboardEventHandler, type ReactNode } from "react";
import { isAxiosError } from "axios";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { apiErrorDetail } from "@/shared/lib/apiErrorDetail";
import { useBodyScrollLock } from "@/shared/lib/useBodyScrollLock";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./profile.module.css";

export async function profileToken() {
  const token = await getBackendJwt();
  if (!token) throw new Error("Missing session");
  return token;
}

export function ErrorMessage({ error, fallback, retry }: {
  error: unknown;
  fallback?: string;
  retry?: () => void;
}) {
  const { language, t } = useTranslation();
  if (!error) return null;
  const detail = isAxiosError(error) && error.response?.data?.detail ? apiErrorDetail(error) : null;
  return (
    <p role="alert" className="flex flex-wrap items-center gap-3 py-3 text-sm text-chess-accent">
      {detail || fallback || t("mypage.error.load")}
      {retry && <button type="button" className="font-bold underline" onClick={retry}>{language === "ko" ? "다시 시도" : "Try again"}</button>}
    </p>
  );
}

export function Loading() {
  const { t } = useTranslation();
  return <p role="status" className="py-10 text-center text-sm text-chess-muted">{t("mypage.loading")}</p>;
}

export function Pager({ page, total, size, onPage, busy }: {
  page: number;
  total: number;
  size: number;
  onPage: (page: number) => void;
  busy?: boolean;
}) {
  const { t } = useTranslation();
  const count = Math.ceil(total / size);
  if (count <= 1) return null;
  return (
    <div className="mt-4 flex flex-wrap items-center justify-center gap-3 text-sm text-chess-muted tabular-nums">
      <span>{t("forum.pagination.showing").replace("{start}", String((page - 1) * size + 1)).replace("{end}", String(Math.min(page * size, total))).replace("{total}", String(total))}</span>
      <button type="button" className={styles.icon} aria-label={t("forum.pagination.prev")} disabled={page === 1 || busy} onClick={() => onPage(page - 1)}><ChevronLeft size={17} /></button>
      <span>{page} / {count}</span>
      <button type="button" className={styles.icon} aria-label={t("forum.pagination.next")} disabled={page >= count || busy} onClick={() => onPage(page + 1)}><ChevronRight size={17} /></button>
    </div>
  );
}

export function shortDate(value: string, full = false) {
  const date = new Date(value);
  const mm = String(date.getMonth() + 1).padStart(2, "0");
  const dd = String(date.getDate()).padStart(2, "0");
  return `${full ? `${date.getFullYear()}.` : ""}${mm}.${dd}`;
}

export function ProfileDialog({ title, children, onClose, width = 480, customHeader, onKeyDown, className = "" }: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  width?: number;
  customHeader?: boolean;
  onKeyDown?: KeyboardEventHandler<HTMLDialogElement>;
  className?: string;
}) {
  const { language } = useTranslation();
  const ref = useRef<HTMLDialogElement>(null);
  useBodyScrollLock(true);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      data-modal-scroll="true"
      className={`${styles.dialog} ${className}`}
      style={{ width }}
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onKeyDown={onKeyDown}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
    >
      <div className={styles.dialogBody}>
        {!customHeader && (
          <header className={styles.heading}>
            <h2>{title}</h2>
            <button type="button" className={styles.icon} aria-label={language === "ko" ? "닫기" : "Close"} onClick={onClose}><X size={20} /></button>
          </header>
        )}
        {children}
      </div>
    </dialog>
  );
}
