"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

export default function CommunityDialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { language } = useTranslation();
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog ref={dialog} className={styles.modal} aria-labelledby={id} onCancel={e => { e.preventDefault(); onClose(); }}>
      <header><h2 id={id}>{title}</h2><button type="button" className={styles.iconButton} aria-label={language === "ko" ? "닫기" : "Close"} onClick={onClose}><X size={18} /></button></header>
      {children}
    </dialog>
  );
}
