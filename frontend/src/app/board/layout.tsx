import { Suspense, type ReactNode } from "react";
import styles from "@/features/community/components/forum-paper.module.css";

import CommunityPageHeader from "@/shared/components/layout/CommunityPageHeader";

export default function BoardLayout({ children }: { children: ReactNode }) {
  return (
    <div className={styles.shell}>
      <CommunityPageHeader variant="board" />
      <Suspense>{children}</Suspense>
    </div>
  );
}
