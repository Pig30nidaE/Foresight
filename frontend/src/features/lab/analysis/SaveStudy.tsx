"use client";

import { isAxiosError } from "axios";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { useMemo, useState, type FormEvent } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { isNetworkFailure } from "@/shared/lib/apiErrorDetail";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import { exportPgn, pathToCursor, type Analysis } from "./game";
import { saveMyStudy } from "./studies";
import { studySizeHint, Transfer } from "./Transfer";
import Dialog from "./Dialog";
import Glyph from "./Glyph";
import styles from "./dialog.module.css";

export default function SaveStudy({ game, title, onClose }: { game: Analysis; title: string; onClose: () => void }) {
  const router = useRouter();
  const client = useQueryClient();
  const { status } = useSession();
  const ko = useSettings().language === "ko";
  const [name, setName] = useState(title.slice(0, 200));
  const { pgn, annotations, variations, tooLarge } = useMemo(() => exportPgn(game), [game]);
  const update = useMutation({
    mutationFn: async () => {
      const token = await getBackendJwt();
      if (!token) throw Error("Sign-in required");
      await saveMyStudy(token, { title: name.trim(), pgn, path: pathToCursor(game) }, game.study);
    },
    onSettled: () => { void client.invalidateQueries({ queryKey: ["private-studies"] }); },
  });
  const pending = update.isPending || update.isSuccess;
  const failure = game.study && isAxiosError(update.error) ? update.error.response?.status : undefined;
  const stale = failure === 409 || failure === 404;

  function save(event: FormEvent) {
    event.preventDefault();
    if (tooLarge || !name.trim() || pending || stale || status !== "authenticated") return;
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
      {tooLarge && <p className={styles.error} role="alert">{studySizeHint(ko)}</p>}
      {update.isError && <p className={styles.error} role="alert">{failure === 404
        ? ko ? "연구를 찾을 수 없습니다. 현재 보드의 변경은 저장되지 않았습니다." : "Study not found. Your board edits were not saved."
        : failure === 409
        ? ko ? "다른 곳에서 수정한 연구입니다. 현재 보드의 변경은 저장되지 않았습니다." : "This study changed elsewhere. Your board edits were not saved."
        : isNetworkFailure(update.error)
          ? ko ? "연결 후 내 연구에서 저장 여부를 확인해 주세요." : "Reconnect and check My studies to see if the study was saved."
          : ko ? "저장하지 못했습니다. 로그인과 기보를 확인해 주세요." : "Save failed. Check your sign-in and notation."}</p>}
      <div className={styles.actions}>
        <Transfer action="forum" game={game} title={name} disabled={tooLarge} className={styles.manuscript}>
          <Glyph name="pen" />{ko ? "원고 편집" : "Edit article"}
        </Transfer>
        {status === "unauthenticated" ? <Transfer game={game} title={name} disabled={tooLarge} action="signin" className={styles.save}>
          {ko ? "로그인 후 저장" : "Sign in to save"}
        </Transfer> : <button type="submit" disabled={stale || tooLarge || !name.trim() || pending || status === "loading"} className={styles.save}>
          <Glyph name="check" />{pending ? (ko ? "저장 중…" : "Saving…") : (ko ? "저장" : "Save")}
        </button>}
      </div>
    </form>
  </Dialog>;
}
