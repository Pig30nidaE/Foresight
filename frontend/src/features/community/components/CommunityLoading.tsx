import { useTranslation } from "@/shared/lib/i18n";
import styles from "./forum-paper.module.css";

export default function CommunityLoading() {
  const { t } = useTranslation();
  return <p role="status" className={styles.status}>{t("forum.loadingShort")}</p>;
}
