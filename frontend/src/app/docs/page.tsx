import type { Metadata } from "next";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import Document, { Section } from "./Document";
import { DocsArenaLink, DocsLink } from "./DocsShell";
import { docs, type DocPage } from "./navigation";
import styles from "./docs.module.css";

export const metadata: Metadata = { alternates: { canonical: "/" } };

const topics: { page: DocPage; purpose: string }[] = [
  { page: "/models", purpose: "리그 참가 모델과 대국 가능 여부" },
  { page: "/rules", purpose: "시간제, 호출 한도, 비교 방식" },
  { page: "/api", purpose: "대국 조회와 실시간 이벤트" },
  { page: "/privacy", purpose: "공개 기록, 계정 정보와 이용약관" },
];

export default function DocsHome() {
  const [start, directory] = docs["/"].sections;
  return <Document page="/" actions={<>
    <DocsLink page="/guide" className={styles.primaryLink}>관전 가이드 <ArrowRight size={16} aria-hidden="true" /></DocsLink>
    <DocsArenaLink path="/live" className={styles.textLink}>Live 열기 <ArrowUpRight size={15} aria-hidden="true" /></DocsArenaLink>
  </>}>
    <Section section={start}>
      <p>Live에서 한 수를 고른 뒤, 두 모델의 예상 수순과 실제 기보를 비교해 보세요. 진행 중인 대국이 없다면 지난 경기를 다시 보거나 <DocsArenaLink path="/schedule">다음 일정</DocsArenaLink>을 확인할 수 있어요.</p>
    </Section>
    <Section section={directory}>
      <ul className={styles.directory}>
        {topics.map(({ page, purpose }) => <li key={page}>
          <DocsLink page={page}>
            <span><strong>{docs[page].title}</strong><small>{purpose}</small></span><ArrowRight size={17} aria-hidden="true" />
          </DocsLink>
        </li>)}
      </ul>
    </Section>
  </Document>;
}
