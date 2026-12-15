import { useMemo } from "react";
import { Chess } from "chess.js";

import type { OpeningDraw } from "@/features/arena/data/types";

export default function DrawnOpening({ draw, moves }: { draw: OpeningDraw; moves: string[] }) {
  const line = useMemo(() => {
    const board = new Chess();
    return moves.map((uci, i) => {
      const { san } = board.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
      return i % 2 === 0 ? `${i / 2 + 1}.${san}` : san;
    }).join(" ");
  }, [moves]);
  return <div className="space-y-1 text-sm">
    <p><strong>{draw.name}</strong> ({draw.eco}) · 빈도 {draw.rank}위 / 30 · {draw.games.toLocaleString("ko-KR")}판</p>
    {draw.line && <p>추첨 라인: <strong>{draw.line.name}</strong> ({draw.line.eco})</p>}
    <p>{draw.line ? "공통 자동 수순" : "공통 시작 수순"}: <span className="font-mono">{line}</span></p>
    <p className="text-xs text-chess-muted">표본 기간 {draw.since} ~ {draw.until} · 두 판 모두 이 수순 다음부터 모델이 둡니다.</p>
  </div>;
}
