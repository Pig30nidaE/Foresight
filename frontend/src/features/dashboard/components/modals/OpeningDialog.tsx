"use client";

import type { ReactNode } from "react";
import { useModalDialog } from "@/shared/hooks/useModalDialog";
import { useBodyScrollLock } from "@/shared/lib/useBodyScrollLock";

export default function OpeningDialog({ title, children, onClose }: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const ref = useModalDialog();
  useBodyScrollLock(true);
  return (
    <dialog ref={ref} aria-label={title}
      className="fixed inset-0 m-0 h-dvh w-full max-h-none max-w-none items-center justify-center overflow-hidden overscroll-none border-0 bg-transparent p-4 text-inherit open:flex backdrop:bg-black/65"
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      {children}
    </dialog>
  );
}
