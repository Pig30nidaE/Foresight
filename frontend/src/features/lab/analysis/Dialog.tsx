import { useId, type ReactNode } from "react";
import { useModalDialog } from "@/shared/hooks/useModalDialog";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { useBodyScrollLock } from "@/shared/lib/useBodyScrollLock";
import Glyph from "./Glyph";
import styles from "./dialog.module.css";

export default function Dialog({ title, kind, onClose, children }: {
  title: string;
  kind: "import" | "save" | "share" | "edit";
  onClose: () => void;
  children: ReactNode;
}) {
  const id = useId();
  const ref = useModalDialog();
  const close = useSettings().language === "ko" ? "닫기" : "Close";
  useBodyScrollLock(true);
  return <dialog ref={ref} className={styles.dialog} data-kind={kind} data-modal-scroll="true"
    aria-labelledby={id} onCancel={onClose}>
    <div className={styles.layout}>
      <header className={styles.header}>
        <h2 id={id}>{title}</h2>
        <button type="button" aria-label={close} title={close} onClick={onClose}><Glyph name="close" /></button>
      </header>
      {children}
    </div>
  </dialog>;
}
