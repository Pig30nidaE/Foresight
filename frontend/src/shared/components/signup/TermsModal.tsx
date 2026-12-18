"use client";

import { useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { SIGNUP_TERMS_SECTIONS } from "@/shared/content/signupTerms";
import styles from "./terms.module.css";

export function TermsModal({ className, children }: { className: string; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { language } = useSettings();
  const korean = language === "ko";

  return (
    <>
      <button className={className} type="button" onClick={() => dialog.current?.showModal()} aria-haspopup="dialog">
        {children}
      </button>
      <dialog ref={dialog} className={styles.dialog} aria-labelledby="signup-terms-title" lang={language}>
        <header>
          <h2 id="signup-terms-title">
            {korean ? "이용약관·개인정보·커뮤니티 규칙" : "Terms, privacy and community rules (Korean)"}
          </h2>
          <button type="button" onClick={() => dialog.current?.close()} aria-label={korean ? "닫기" : "Close"}>
            <X size={19} aria-hidden />
          </button>
        </header>
        <div className={styles.copy} tabIndex={0} lang="ko">
          {SIGNUP_TERMS_SECTIONS.map(({ id, title, body }) => (
            <section key={id}>
              <h3>{title}</h3>
              <p>{body}</p>
            </section>
          ))}
          <nav lang={language} aria-label={korean ? "정책 문서" : "Policies"}>
            <a href="/policy?tab=terms" target="_blank" rel="noopener noreferrer">
              {korean ? "이용약관 (새 탭)" : "Terms of use (new tab)"}
            </a>
            <a href="/policy?tab=privacy" target="_blank" rel="noopener noreferrer">
              {korean ? "개인정보처리방침 (새 탭)" : "Privacy policy (new tab)"}
            </a>
            <a href="/docs/privacy" target="_blank" rel="noopener noreferrer">
              {korean ? "개인정보처리방침 전문 보기 (새 탭)" : "Full privacy policy (new tab)"}
            </a>
          </nav>
        </div>
        <footer>
          <button type="button" onClick={() => dialog.current?.close()}>{korean ? "확인했습니다" : "Done"}</button>
        </footer>
      </dialog>
    </>
  );
}
