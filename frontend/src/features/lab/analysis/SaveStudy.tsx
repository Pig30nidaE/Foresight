"use client";

import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { useMemo, useState, type FormEvent } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { exportPgn, pathToCursor, type Analysis } from "./game";
import { saveMyStudy } from "./studies";
import { Transfer } from "./Transfer";
import Dialog from "./Dialog";
import Glyph from "./Glyph";
import styles from "./dialog.module.css";

export default function SaveStudy({ game, title, onClose }: { game: Analysis; title: string; onClose: () => void }) {
  const router = useRouter();
  const client = useQueryClient();
  const { status } = useSession();
  const ko = useSettings().language === "ko";
  const [name, setName] = useState(title.slice(0, 200));
  const { pgn, annotations, variations } = useMemo(() => exportPgn(game), [game]);
  const update = useMutation({
    mutationFn: async () => {
      const token = await getBackendJwt();
      if (!token) throw Error("Sign-in required");
      await saveMyStudy(token, { title: name.trim(), pgn, path: pathToCursor(game) }, game.studyId);
    },
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["private-studies"] }); },
  });
  const pending = update.isPending || update.isSuccess;

  function save(event: FormEvent) {
    event.preventDefault();
    if (!name.trim() || pending || status !== "authenticated") return;
    update.mutate(undefined, { onSuccess: () => router.push("/mypage?tab=studies") });
  }

  return <Dialog title={ko ? "내 연구에 저장" : "Save to my studies"} kind="save" onClose={onClose}>
    <form className={styles.form} onSubmit={save} inert={pending} aria-busy={pending}>
      <label className={styles.label}>{ko ? "제목" : "Title"}
        <input value={name} maxLength={200} required onChange={e => setName(e.target.value)} />
      </label>
      <div className={styles.count}>
        <span>{ko ? `변화도 ${variations}개 · 주석 ${annotations}개` : `Variations: ${variations} · Annotations: ${annotations}`}</span>
        <span>{ko ? "비공개" : "Private"}</span>
      </div>
      {update.isError && <p className={styles.error} role="alert">{ko ? "저장하지 못했습니다. 로그인과 기보를 확인해 주세요." : "Save failed. Check your sign-in and notation."}</p>}
      <div className={styles.actions}>
        <Transfer action="forum" game={game} title={name} className={styles.manuscript}>
          <Glyph name="pen" />{ko ? "원고 편집" : "Edit article"}
        </Transfer>
        {status === "unauthenticated" ? <Transfer game={game} title={name} action="signin" className={styles.save}>
          {ko ? "로그인 후 저장" : "Sign in to save"}
        </Transfer> : <button type="submit" disabled={!name.trim() || pending || status === "loading"} className={styles.save}>
          <Glyph name="check" />{pending ? (ko ? "저장 중…" : "Saving…") : (ko ? "저장" : "Save")}
        </button>}
      </div>
    </form>
  </Dialog>;
}
