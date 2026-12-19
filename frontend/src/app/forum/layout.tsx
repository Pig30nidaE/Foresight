import { Suspense, type ReactNode } from "react";

import styles from "@/features/community/components/forum-paper.module.css";

export default function ForumLayout({ children }: { children: ReactNode }) {
  return (
    <div className={styles.shell}><Suspense>{children}</Suspense></div>
  );
}
