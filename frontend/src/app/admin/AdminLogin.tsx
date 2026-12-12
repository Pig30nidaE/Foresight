"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { arenaAdmin, errorMessage } from "@/features/arena/admin/client";
import styles from "./admin.module.css";

export default function AdminLogin({ configured }: { configured: boolean }) {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !configured) return;
    setPending(true); setError("");
    try {
      await arenaAdmin.login(password);
      setPassword("");
      router.refresh();
    } catch (error) {
      setError(errorMessage(error));
    } finally { setPending(false); }
  }

  return <main className={styles.shell} id="main-content">
    <section className={styles.loginCard} aria-labelledby="admin-title">
      <p className={styles.muted}>FORESIGHT ARENA · LOCAL ADMIN</p>
      <h1 id="admin-title">관리자 로그인</h1>
      <p className={styles.muted}>로컬 전용 임시 관리 콘솔입니다.</p>
      {!configured ? <p className={styles.error} role="alert">서버의 ARENA_ADMIN_TOKEN을 32자 이상의 무작위 값으로 설정한 뒤 프론트엔드와 백엔드를 다시 시작하세요.</p> : <form onSubmit={login}>
        <label className={styles.formField}><span>관리자 비밀번호</span><input type="password" required autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} /></label>
        {error && <p className={styles.error} role="alert">{error}</p>}
        <button type="submit" className={styles.primary} disabled={pending || !password}>{pending ? "확인 중…" : "로그인"}</button>
      </form>}
    </section>
  </main>;
}
