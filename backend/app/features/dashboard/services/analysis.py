"""
게임 데이터 분석 서비스 — 순수 Python 통계 처리
"""
from collections import Counter, defaultdict
from heapq import nlargest
from io import StringIO
from typing import List, Optional

import chess.pgn

from app.models.schemas import GameSummary, OpeningStats, PerformanceSummary, Platform
from app.shared.services import opening_db
from app.shared.services.pgn_parser import ParsedGame


class _BothMovesFound(Exception):
    """The rest of the game has no bearing on the first move of either color."""


class _FirstMoves(chess.pgn.BaseVisitor[tuple[str | None, str | None]]):
    white: str | None = None
    black: str | None = None

    def begin_variation(self):
        return chess.pgn.SKIP

    def visit_move(self, board: chess.Board, move: chess.Move) -> None:
        if board.turn == chess.WHITE:
            self.white = board.san(move)
        else:
            self.black = board.san(move)
        if self.white and self.black:
            raise _BothMovesFound

    def result(self):
        return self.white, self.black


def _extract_first_moves(pgn: str) -> tuple[str | None, str | None]:
    if not pgn:
        return None, None
    visitor = _FirstMoves()
    try:
        chess.pgn.read_game(StringIO(pgn), Visitor=lambda: visitor)
    except (_BothMovesFound, ValueError):
        # Keep only legal mainline moves seen before a malformed move.
        pass
    return visitor.result()


def _score(counts: Counter) -> dict:
    total = counts.total()
    return {
        "games": total, "wins": counts["win"], "losses": counts["loss"], "draws": counts["draw"],
        "win_rate": round(counts["win"] / total * 100, 1) if total else 0.0,
    }


class AnalysisService:
    def get_performance_summary(
        self, username: str, platform: Platform, games: list[GameSummary], time_class: str = "blitz",
    ) -> PerformanceSummary:
        # load_games has already applied the requested speed before the result limit.
        counts = Counter(game.result.value for game in games)
        return PerformanceSummary(
            username=username, platform=platform, time_class=time_class,
            total_games=len(games), wins=counts["win"], losses=counts["loss"], draws=counts["draw"],
            win_rate=round(counts["win"] / len(games) * 100, 1) if games else 0.0,
            top_openings=self.get_opening_stats(games, top_n=5),
        )

    def get_opening_stats(self, games: list[GameSummary], top_n: int = 10) -> list[OpeningStats]:
        openings = defaultdict(Counter)
        for game in games:
            key = (game.opening_eco or "Unknown", game.opening_name or "Unknown")
            openings[key][game.result.value] += 1
        top = nlargest(top_n, openings.items(), key=lambda entry: entry[1].total())
        return [OpeningStats(eco=eco, name=name, **_score(counts)) for (eco, name), counts in top]

    def get_result_trend(self, games: list[GameSummary]) -> list[dict]:
        # The original ascending sort selected the last 20, including the last
        # occurrences at a tied timestamp. Keep that ordering for the chart.
        latest = nlargest(20, enumerate(games), key=lambda entry: (entry[1].played_at or "", entry[0]))
        return [
            {
                "played_at": game.played_at,
                "win": int(game.result == "win"),
                "loss": int(game.result == "loss"),
                "draw": int(game.result == "draw"),
            }
            for _, game in reversed(latest)
        ]

    def get_first_move_stats(self, games: list[GameSummary], username: str) -> dict:
        by_color = {"white": defaultdict(Counter), "black": defaultdict(Counter)}
        for game in games:
            white, black = _extract_first_moves(game.pgn or "")
            if white and game.white.lower() == username:
                by_color["white"][white][game.result.value] += 1
            if black and game.black.lower() == username:
                by_color["black"][black][game.result.value] += 1

        def preferred(moves):
            return [
                {"eco": move, "first_move_category": move, **_score(counts)}
                for move, counts in nlargest(7, moves.items(), key=lambda entry: entry[1].total())
                if counts.total() >= 5
            ]

        return {"white": preferred(by_color["white"]), "black": preferred(by_color["black"]),
                "total_games": len(games)}

    def get_opening_tree(self, games: list[GameSummary]) -> list[dict]:
        """Group by opening family, then variation. Keep only the displayed game links."""
        families = {}
        result_fields = {"win": "wins", "loss": "losses", "draw": "draws"}

        def node(prefix: str, name: str) -> dict:
            return {"eco_prefix": prefix, "name": name, "games": 0, "wins": 0, "losses": 0,
                    "draws": 0, "top_games": []}

        for game in games:
            eco = game.opening_eco or "Unknown"
            name = game.opening_name or "Unknown"
            if name != "Unknown":
                base = name.partition(":")[0].strip()
            elif game.opening_eco:
                base = opening_db.get_name_by_eco(eco[:3]) or eco[0] + "xx"
            else:
                base = "Unknown"
            if base not in families:
                families[base] = node(eco[0], base)
                families[base]["children"] = {}
            parent = families[base]
            children = parent["children"]
            key = (eco[:3], name)
            if key not in children:
                children[key] = node(eco[:3], name)
            child = children[key]
            result = game.result.value
            field = result_fields[result]
            link = None
            for current in (parent, child):
                current["games"] += 1
                current[field] += 1
                if game.url and len(current["top_games"]) < 20:
                    if link is None:
                        link = {
                            "url": game.url, "result": result, "opening_name": name,
                            "played_at": game.played_at, "white": game.white, "black": game.black,
                        }
                    current["top_games"].append(link)

        tree = sorted(families.values(), key=lambda parent: parent["games"], reverse=True)
        for parent in tree:
            parent["children"] = nlargest(10, parent["children"].values(), key=lambda child: child["games"])
            for current in (parent, *parent["children"]):
                current["win_rate"] = round(current["wins"] / current["games"] * 100, 1)
        return tree

    def get_best_worst_openings(
        self, games: list[GameSummary], min_games: int = 10
    ) -> dict:
        """
        MVP 섹션 2-B: 베스트/워스트 오프닝 요약

        qualified 집합이 2개 미만이면 min_games 임계값을 점진적으로 완화하여
        서로 다른 best/worst를 확보한다. 오프닝이 단 1종류뿐이면
        worst=None 을 반환해 "데이터 부족" 상태를 프론트에 정직하게 알린다.
        """
        stats = self.get_opening_stats(games, top_n=50)
        if not stats:
            return {"best": None, "worst": None, "all": []}

        qualified = [s for s in stats if s.games >= min_games]
        if len(qualified) < 2:
            for fallback in [5, 3, 1]:
                qualified = [s for s in stats if s.games >= fallback]
                if len(qualified) >= 2:
                    break

        if len(qualified) == 1:
            sole = qualified[0]
            return {
                "best": {
                    "eco": sole.eco,
                    "name": sole.name,
                    "win_rate": sole.win_rate,
                    "games": sole.games,
                },
                "worst": None,
                "all": [
                    {
                        "eco": sole.eco,
                        "name": sole.name,
                        "games": sole.games,
                        "win_rate": sole.win_rate,
                        "wins": sole.wins,
                        "losses": sole.losses,
                        "draws": sole.draws,
                    }
                ],
            }

        best  = max(qualified, key=lambda x: x.win_rate)
        rest  = [s for s in qualified if s.eco != best.eco] or qualified
        worst = min(rest, key=lambda x: x.win_rate)

        return {
            "best": {
                "eco": best.eco,
                "name": best.name,
                "win_rate": best.win_rate,
                "games": best.games,
            },
            "worst": {
                "eco": worst.eco,
                "name": worst.name,
                "win_rate": worst.win_rate,
                "games": worst.games,
            },
            "all": [
                {
                    "eco": s.eco,
                    "name": s.name,
                    "games": s.games,
                    "win_rate": s.win_rate,
                    "wins": s.wins,
                    "losses": s.losses,
                    "draws": s.draws,
                }
                for s in qualified[:10]
            ],
        }

    # ── Step 5: PGN 기반 시간 압박 분석 ─────────────────────────

    def get_time_pressure_stats(
        self,
        parsed_games: List[ParsedGame],
        username: str,
    ) -> dict:
        """
        MVP 섹션 3-A: 시간 압박 분석
        기물 기반 페이즈 × 시간 압박 여부 교차 집계.
        Lichess move_analysis가 있으면 압박 상황에서의 엔진 판정(Blunder 등)을 함께 집계.
        """
        uname = username.lower()

        total = len(parsed_games)
        clocked = [g for g in parsed_games
                   if any(m.clock_after is not None for m in g.moves)]

        if not clocked:
            return {
                "total_games": total,
                "games_with_clock": 0,
                "overall": {},
                "by_phase": [],
                "per_move": [],
            }

        def _my_color(g: ParsedGame) -> Optional[str]:
            if g.white.lower() == uname:
                return "white"
            if g.black.lower() == uname:
                return "black"
            return None

        # 수 레코드 평탄화
        data: list[dict] = []
        for g in clocked:
            my_color = _my_color(g)
            for m in g.moves:
                if m.clock_after is None:
                    continue
                is_mine = (my_color == m.color) if my_color else True
                data.append({
                    "game_id": g.game_id,
                    "color": m.color,
                    "is_mine": is_mine,
                    "move_number": m.move_number,
                    "phase": m.phase,
                    "clock_after": m.clock_after,
                    "time_spent": m.time_spent,
                    "is_pressure": m.is_time_pressure,
                    "judgment": m.judgment,
                })

        if not data:
            return {"total_games": total, "games_with_clock": 0,
                    "overall": {}, "by_phase": [], "per_move": []}

        my_data = [r for r in data if r["is_mine"]] if uname else data

        # ── Overall ──────────────────────────────────────────────
        def _summarise(sub: list[dict]) -> dict:
            if not sub:
                return {}
            n = len(sub)
            p = sum(1 for r in sub if r["is_pressure"])
            times = [r["time_spent"] for r in sub if r["time_spent"] is not None]
            out = {
                "total_moves": int(n),
                "pressure_moves": int(p),
                "pressure_ratio": round(p / n, 4) if n else 0.0,
                "avg_time_spent": round(sum(times) / len(times), 2) if times else None,
            }
            q = _under_pressure_quality(sub)
            if q is not None:
                out["under_pressure_quality"] = q
            return out

        def _under_pressure_quality(sub: list[dict]) -> Optional[dict]:
            """시간 압박인 수 중 Lichess 엔진 판정이 붙은 수만 집계."""
            pressure = [r for r in sub if r["is_pressure"]]
            if not pressure:
                return None
            judged = [r for r in pressure if r.get("judgment")]
            if not judged:
                return None

            def _cnt(name: str) -> int:
                return sum(1 for r in judged if r.get("judgment") == name)

            bl = _cnt("Blunder")
            mi = _cnt("Mistake")
            ia = _cnt("Inaccuracy")
            nj = len(judged)
            severe = bl + mi
            return {
                "pressure_moves": int(len(pressure)),
                "judged_moves": int(nj),
                "blunders": int(bl),
                "mistakes": int(mi),
                "inaccuracies": int(ia),
                "severe_under_pressure_ratio": round(severe / nj, 4) if nj else 0.0,
                "blunder_under_pressure_ratio": round(bl / nj, 4) if nj else 0.0,
            }

        overall: dict = {}
        if uname:
            overall["mine"] = _summarise(my_data)
        else:
            overall["white"] = _summarise([r for r in data if r["color"] == "white"])
            overall["black"] = _summarise([r for r in data if r["color"] == "black"])

        # ── By Phase ─────────────────────────────────────────────
        by_phase = []
        for phase in ["opening", "middlegame", "endgame"]:
            sub = [r for r in (my_data if uname else data) if r["phase"] == phase]
            if not sub:
                continue
            n = len(sub)
            p = sum(1 for r in sub if r["is_pressure"])
            times = [r["time_spent"] for r in sub if r["time_spent"] is not None]
            by_phase.append({
                "phase": phase,
                "moves": int(n),
                "pressure_moves": int(p),
                "pressure_ratio": round(p / n, 4) if n else 0.0,
                "avg_time_spent": round(sum(times) / len(times), 2) if times else None,
            })

        # ── Per Move (수 번호 1~40, 이후 생략) ────────────────────
        per_move: list[dict] = []
        base = my_data if uname else data
        for mn in range(1, 41):
            sub = [r for r in base if r["move_number"] == mn]
            if not sub:
                continue
            n = len(sub)
            p = sum(1 for r in sub if r["is_pressure"])
            times = [r["time_spent"] for r in sub if r["time_spent"] is not None]
            per_move.append({
                "move_number": mn,
                "games": int(n),
                "pressure_pct": round(p / n * 100, 1) if n else 0.0,
                "avg_time_spent": round(sum(times) / len(times), 2) if times else None,
            })

        return {
            "total_games": total,
            "games_with_clock": len(clocked),
            "overall": overall,
            "by_phase": by_phase,
            "per_move": per_move,
        }
