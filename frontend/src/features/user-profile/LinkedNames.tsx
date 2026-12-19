import { useState } from "react";
import Link from "next/link";
import { useSession } from "next-auth/react";
import { Link2, LogIn, Pencil, Settings2, Unlink, UserRoundCog } from "lucide-react";
import { useTranslation } from "@/shared/lib/i18n";
import { ErrorMessage, ProfileDialog } from "./controls";
import { useProfileUpdate } from "./useProfileUpdate";
import type { MeProfile } from "./types";
import styles from "./settings.module.css";
import ui from "./profile.module.css";

const platforms = {
  lichess: { name: "Lichess", field: "lichess_username", pattern: "[A-Za-z][A-Za-z0-9_\\-]{0,28}[A-Za-z0-9]", max: 30 },
  "chess.com": { name: "Chess.com", field: "chesscom_username", pattern: "[A-Za-z0-9][A-Za-z0-9_\\-]{1,23}[A-Za-z0-9]", max: 25 },
} as const;
type Platform = keyof typeof platforms;
const ids: Platform[] = ["lichess", "chess.com"];

function Registration({ profile, platform, onClose }: { profile: MeProfile; platform: Platform; onClose: () => void }) {
  const { language, t } = useTranslation();
  const ko = language === "ko";
  const { name, field, pattern, max } = platforms[platform];
  const registered = profile[field];
  const [username, setUsername] = useState(registered ?? "");
  const save = useProfileUpdate();
  const rule = platform === "lichess" ? (ko ? "영문으로 시작하는 2~30자" : "2–30 characters, starting with a letter") : (ko ? "영문 또는 숫자로 시작하는 3~25자" : "3–25 characters, starting with a letter or digit");
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      if (!save.isPending) save.mutate({ [field]: username.trim() }, { onSuccess: onClose });
    }}>
      <label className="font-bold" htmlFor="chess-username">{name} {ko ? "사용자명" : "username"}</label>
      <input id="chess-username" className={`${ui.field} mt-2`} autoCapitalize="none" autoComplete="off" spellCheck={false} required
        value={username} disabled={save.isPending} pattern={pattern} maxLength={max} title={rule} aria-describedby="username-rule"
        onChange={(event) => setUsername(event.target.value.trim())} />
      <p id="username-rule" className="mt-2 text-xs text-chess-muted">{rule} · A–Z, a–z, 0–9, _, -</p>
      <p className="my-4 text-sm text-chess-muted">{ko ? "공개 대국에서 내 수를 구분하는 분석용 이름입니다. 계정 소유권을 인증하거나 로그인 정보를 연결하지 않습니다." : "This name identifies your moves in public games for analysis. It doesn’t verify ownership or connect your sign-in credentials."}</p>
      {registered && <Link className="text-sm font-medium text-chess-analysis underline" href={`/dashboard?${new URLSearchParams({ platform, username: registered, timeClass: "blitz" })}`}>{ko ? "대국 불러오기" : "View games"}</Link>}
      <ErrorMessage error={save.error} fallback={t("mypage.error.profileSave")} />
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
        {registered ? (
          <button type="button" className="inline-flex items-center gap-2 text-chess-accent" disabled={save.isPending} onClick={() => {
            if (window.confirm(ko ? `${name} 사용자명을 삭제할까요?` : `Remove your ${name} username?`)) save.mutate({ [field]: null }, { onSuccess: onClose });
          }}><Unlink size={17} />{ko ? "등록 해제" : "Remove"}</button>
        ) : <button type="button" onClick={onClose}>{t("settings.cancel")}</button>}
        <button type="submit" className={ui.primary} disabled={save.isPending || username === registered}>
          <Link2 size={18} />{save.isPending ? t("mypage.saving") : t("mypage.save")}
        </button>
      </div>
    </form>
  );
}

export default function LinkedNames({ profile }: { profile: MeProfile }) {
  const { data: session } = useSession();
  const ko = useTranslation().language === "ko";
  const [dialog, setDialog] = useState<Platform | "login" | null>(null);
  const provider = session && "provider" in session ? session.provider : null;
  const name = provider === "discord" ? "Discord" : provider === "google" ? "Google" : provider === "lichess" ? "Lichess" : (ko ? "로그인 계정" : "Sign-in account");
  const close = () => setDialog(null);
  return (
    <section>
      <header className={ui.heading}><h3>{ko ? "연결 계정" : "Linked accounts"}</h3></header>
      <button type="button" className={styles.linked} onClick={() => setDialog("login")} aria-haspopup="dialog">
        <b>{name}</b><span>{ko ? "로그인 계정" : "Sign-in account"}</span><UserRoundCog />
      </button>
      {ids.map((id) => {
        const platform = platforms[id];
        const username = profile[platform.field];
        return (
          <button key={id} type="button" className={styles.linked} onClick={() => setDialog(id)} aria-haspopup="dialog">
            <b>{platform.name}</b><span>{username ? `${username} · ${ko ? "분석용" : "Analysis only"}` : (ko ? "사용자명 등록" : "Register username")}</span>
            {username ? <Settings2 /> : <Pencil />}
          </button>
        );
      })}
      {dialog === "login" ? (
        <ProfileDialog title={ko ? "로그인 계정" : "Sign-in account"} onClose={close}>
          <div className="flex items-center gap-3 py-3"><LogIn size={18} /><b>{name}</b>{profile.email}</div>
          <p className="text-chess-muted">{ko ? "내 대국을 분석하려면 체스 계정의 사용자명을 등록하세요." : "Register a chess username to analyze your games."}</p>
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <button type="button" onClick={close}>{ko ? "나중에" : "Later"}</button>
            <button className={ui.primary} onClick={() => setDialog("lichess")}><Link2 size={18} />{ko ? "체스 계정 등록" : "Register username"}</button>
          </div>
        </ProfileDialog>
      ) : dialog && (
        <ProfileDialog title={ko ? "체스 계정 등록" : "Register a chess username"} onClose={close}>
          <div className={ui.menu}>
            {ids.map((id) => <button type="button" key={id} aria-pressed={id === dialog} onClick={() => setDialog(id)}>{platforms[id].name}</button>)}
          </div>
          <Registration key={dialog} platform={dialog} profile={profile} onClose={close} />
        </ProfileDialog>
      )}
    </section>
  );
}
