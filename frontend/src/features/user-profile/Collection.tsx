import { useEffect, useState } from "react";
import { isAxiosError } from "axios";
import Link from "next/link";
import { ChevronLeft, ChevronRight, Eye, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "@/shared/lib/i18n";
import { userProfileHref } from "@/shared/lib/userProfileHref";
import { getMyBrilliantCards, getPublicBrilliantCards } from "./api";
import type { BrilliantCard, MeProfile, UserPublicProfile } from "./types";
import { ErrorMessage, Loading, Pager, ProfileDialog, profileToken, shortDate } from "./controls";
import ProfileBanner from "./ProfileBanner";
import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";
import styles from "./collection.module.css";
import ui from "./profile.module.css";

const pageSize = 4;
const editions = [styles.jade, styles.plum, styles.wine, styles.navy];

function Move({ card }: { card: BrilliantCard }) {
  return <b>{card.move_number}{card.color === "white" ? "." : "..."}{card.san}<em> !!</em></b>;
}

function CardBoard({ card }: { card: BrilliantCard }) {
  return (
    <div className={styles.board}>
      <PositionThumbnail fen={card.fen_after} orientation={card.color} lastMove={{ from: card.uci.slice(0, 2), to: card.uci.slice(2, 4) }} />
    </div>
  );
}

function serial(number: number) {
  return `Nº ${String(number).padStart(3, "0")}`;
}

type CollectionProps =
  | { profile: MeProfile; visitor?: false; onAccessLost?: never }
  | { profile: UserPublicProfile; visitor: true; onAccessLost: () => void };

export default function Collection({ profile, visitor = false, onAccessLost }: CollectionProps) {
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const [page, setPage] = useState(1);
  const [selection, setSelection] = useState<{ number: number; id?: string } | null>(null);
  const visible = !visitor || profile.collection_public;
  const cards = useQuery({
    queryKey: ["brilliant-cards", visitor, profile.id, page],
    queryFn: async ({ signal }) => visitor
      ? getPublicBrilliantCards(profile.public_id, page, pageSize, signal)
      : getMyBrilliantCards(await profileToken(), page, pageSize, signal),
    enabled: visible,
    ...(visitor && { staleTime: 0, gcTime: 0, retry: false }),
  });
  // Paging can discover a privacy change before the profile itself is refetched.
  const status = isAxiosError(cards.error) ? cards.error.response?.status : undefined;
  const denied = visitor && (status === 403 || status === 404);
  useEffect(() => {
    if (denied) onAccessLost?.();
  }, [denied, onAccessLost]);
  if (denied) return <ErrorMessage error={cards.error} retry={cards.refetch} fallback={t("profilePublic.error.load")} />;

  const total = cards.data?.total ?? profile.collection_count ?? 0;
  const first = total - (page - 1) * pageSize;
  // New cards are prepended. Track the open card by identity and use its
  // collection number to follow it across a page boundary after a refresh.
  const items = cards.isSuccess ? cards.data.items : undefined;
  const index = !selection || !items ? -1 : selection.id
    ? items.findIndex(item => item.id === selection.id) : first - selection.number;
  const card = items?.[index];
  const number = card ? first - index : selection?.number ?? 0;
  if (selection && cards.isSuccess && !cards.isFetching) {
    if (card) {
      if (selection.id !== card.id || selection.number !== number) setSelection({ id: card.id, number });
    } else {
      const target = Math.floor((total - number) / pageSize) + 1;
      if (target === page || target < 1) setSelection(null);
      else setPage(target);
    }
  }
  const moveBy = (delta: number) => {
    if (!card || total < 2) return;
    const next = (total - number + delta + total) % total;
    setPage(Math.floor(next / pageSize) + 1);
    setSelection({ number: total - next });
  };
  const heading = ko ? "명수 컬렉션" : "Brilliant collection";
  return (
    <section className="pt-5" aria-label={heading}>
      <ProfileBanner profile={profile} />
      <header className="flex min-h-[78px] items-center justify-between gap-3">
        <h2 className="text-xl font-bold tracking-tight sm:text-2xl">{heading}</h2>
        {!visitor && (
          <Link href={userProfileHref(profile)} className="flex min-h-11 items-center gap-2 text-sm font-medium text-chess-analysis sm:gap-3">
            <Eye size={16} />{ko ? "방문자 보기" : "Visitor view"}
          </Link>
        )}
      </header>
      {!visible ? (
        <p className={ui.empty}>{ko ? "비공개 컬렉션입니다." : "This collection is private."}</p>
      ) : cards.isPending ? <Loading /> : cards.isError ? (
        <ErrorMessage error={cards.error} retry={cards.refetch} fallback={t("profilePublic.error.load")} />
      ) : !total ? (
        <div className={ui.empty}>
          {visitor ? (ko ? "아직 수집한 명수가 없습니다." : "No cards collected yet.") : (
            <>
              <p>{ko ? "등록한 계정의 대국에서 Brilliant를 두면 카드가 쌓입니다." : "Earn cards for Brilliant moves in games analyzed under a registered username."}</p>
              {"chesscom_username" in profile && (profile.chesscom_username || profile.lichess_username) ? (
                <Link href={`/dashboard?${new URLSearchParams({ platform: profile.chesscom_username ? "chess.com" : "lichess", username: profile.chesscom_username || profile.lichess_username!, timeClass: "blitz" })}`}>{ko ? "내 대국 분석하기" : "Analyze my games"}</Link>
              ) : <Link href="/mypage?tab=account">{ko ? "체스 계정 등록" : "Register a username"}</Link>}
            </>
          )}
        </div>
      ) : (
        <>
          <div className={styles.grid}>
            {cards.data.items.map((item, i) => (
              <button type="button" key={item.id} className={`${styles.card} ${editions[(first - i) % 4]}`} onClick={() => setSelection({ id: item.id, number: first - i })} aria-haspopup="dialog">
                <div className={styles.byline}><small>{serial(first - i)}</small><Move card={item} /></div>
                <CardBoard card={item} />
                <div className={styles.caption}>
                  <strong title={item.opening ?? undefined}>{item.opening ?? "Brilliant"}</strong>
                  <time dateTime={item.collected_at}>{shortDate(item.collected_at)}</time>
                </div>
              </button>
            ))}
          </div>
          <Pager page={page} onPage={setPage} size={pageSize} total={total} />
        </>
      )}
      {visible && selection && (
        <ProfileDialog title={heading} width={540} customHeader className={`${styles.expanded} ${editions[number % 4] ?? styles.jade}`} onClose={() => setSelection(null)} onKeyDown={(event) => {
          if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
            event.preventDefault();
            moveBy(event.key === "ArrowLeft" ? -1 : 1);
          }
        }}>
          <header className={styles.expandedHeader}>
            <small>{card && serial(number)}</small>
            <h2>What Foresight!</h2>
            <button type="button" onClick={() => setSelection(null)} aria-label={ko ? "닫기" : "Close"}><X size={20} /></button>
          </header>
          {card ? (
            <>
              <CardBoard card={card} />
              <div className={styles.expandedCaption} aria-live="polite"><Move card={card} /><strong>{card.opening}</strong></div>
              <footer>
                <button type="button" disabled={total === 1} aria-label={t("forum.pagination.prev")} onClick={() => moveBy(-1)}><ChevronLeft /></button>
                <time dateTime={card.collected_at}>{shortDate(card.collected_at, true)}</time>
                <button type="button" disabled={total === 1} aria-label={t("forum.pagination.next")} onClick={() => moveBy(1)}><ChevronRight /></button>
              </footer>
            </>
          ) : cards.isError ? <ErrorMessage error={cards.error} retry={cards.refetch} /> : <Loading />}
        </ProfileDialog>
      )}
    </section>
  );
}
