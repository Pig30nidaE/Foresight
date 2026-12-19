import type { ReactNode } from "react";
import Image from "next/image";
import styles from "./auth.module.css";

export function AuthBrand() {
  return (
    <div className={styles.brand}>
      <Image src="/chess/knight.png" width={39} height={52} alt="" loading="eager" />
      <Image src="/chess/wordmark.png" width={176} height={47} alt="Foresight Chess" loading="eager" />
    </div>
  );
}

export function AuthPanel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.panel} aria-labelledby="auth-title">
      <AuthBrand />
      <h1 id="auth-title">{title}</h1>
      {children}
    </section>
  );
}
