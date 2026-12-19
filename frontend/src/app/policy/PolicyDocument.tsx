"use client";

import Link from "next/link";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { PRIVACY_SECTIONS, TERMS_SECTIONS } from "@/shared/content/signupTerms";
import styles from "./policy.module.css";

const documents = {
  terms: { ko: "이용약관", en: "Terms of use", sections: TERMS_SECTIONS },
  privacy: { ko: "개인정보처리방침", en: "Privacy policy", sections: PRIVACY_SECTIONS },
};

export default function PolicyDocument({ tab }: { tab: keyof typeof documents }) {
  const { language } = useSettings();
  const korean = language === "ko";
  const document = documents[tab];

  return (
    <div className={styles.page} lang={language}>
      <header className={styles.header}>
        <nav aria-label={korean ? "정책 문서" : "Policies"}>
          {Object.entries(documents).map(([id, policy]) => (
            <Link key={id} href={`/policy?tab=${id}`} aria-current={id === tab ? "page" : undefined}>
              {policy[language]}
            </Link>
          ))}
        </nav>
        <a className={styles.full} href="/docs/privacy" target="_blank" rel="noopener noreferrer">
          {korean ? "개인정보처리방침 전문 보기 (새 탭)" : "Full privacy policy (Korean, new tab)"}
        </a>
      </header>
      <div className={styles.layout}>
        <nav aria-label={korean ? "목차" : "Contents"}>
          <ol lang="ko" className={styles.contents}>
            {document.sections.map(({ id, title }) => (
              <li key={id}><a href={`#${id}`}>{title}</a></li>
            ))}
          </ol>
        </nav>
        <article className={styles.document}>
          <h1>{document[language]}</h1>
          {document.sections.map(({ id, title, body }, index) => (
            <section lang="ko" key={id} id={id} tabIndex={-1}>
              <h2>제{index + 1}조　{title}</h2>
              <p>{body}</p>
            </section>
          ))}
          <a className={styles.contact} href="mailto:official@fsight.app">
            {korean ? "문의" : "Contact"}　official@fsight.app
          </a>
        </article>
      </div>
    </div>
  );
}
