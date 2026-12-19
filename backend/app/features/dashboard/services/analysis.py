"""
게임 데이터 분석 서비스 — 순수 Python 통계 처리
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import nlargest
from io import StringIO

import chess.pgn

from app.models.schemas import GameSummary, OpeningStats, PerformanceSummary, Platform
from app.shared.services import opening_db
from app.shared.services.pgn_parser import ClockMove, clock_moves


@dataclass(slots=True)
class _ClockTotals:
    moves: int = 0
    pressure: int = 0
    spent: float = 0
    timed: int = 0

    def add(self, move: ClockMove) -> None:
        self.moves += 1
        self.pressure += move.pressure
        if move.time_spent is not None:
            self.spent += move.time_spent
            self.timed += 1

    def average(self) -> float | None:
        return round(self.spent / self.timed, 2) if self.timed else None

    def summary(self, count_key: str) -> dict:
        return {
            count_key: self.moves, "pressure_moves": self.pressure,
            "pressure_ratio": round(self.pressure / self.moves, 4), "avg_time_spent": self.average(),
        }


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

    def get_time_pressure_stats(self, games: list[GameSummary], username: str, threshold: float) -> dict:
        """Count only clocks attributable to the requested player, one game at a time."""
        player = username.lower()
        total = clocked = 0
        overall = _ClockTotals()
        phases = defaultdict(_ClockTotals)
        numbers = defaultdict(_ClockTotals)
        judgments = Counter()

        for game in games:
            moves = clock_moves(game, player, threshold)
            if moves is None:
                continue
            total += 1
            if not moves:
                continue
            clocked += 1
            for move in moves:
                overall.add(move)
                phases[move.phase].add(move)
                if move.number <= 40:
                    numbers[move.number].add(move)
                if move.pressure and move.judgment:
                    judgments[move.judgment] += 1

        mine = overall.summary("total_moves") if clocked else {}
        if judgments:
            judged = judgments.total()
            blunders = judgments["Blunder"]
            mistakes = judgments["Mistake"]
            mine["under_pressure_quality"] = {
                "pressure_moves": overall.pressure, "judged_moves": judged,
                "blunders": blunders, "mistakes": mistakes, "inaccuracies": judgments["Inaccuracy"],
                "severe_under_pressure_ratio": round((blunders + mistakes) / judged, 4),
                "blunder_under_pressure_ratio": round(blunders / judged, 4),
            }
        return {
            "total_games": total,
            "games_with_clock": clocked,
            "overall": {"mine": mine} if clocked else {},
            "by_phase": [
                {"phase": name, **phases[name].summary("moves")}
                for name in ("opening", "middlegame", "endgame") if name in phases
            ],
            "per_move": [
                {"move_number": number, "games": group.moves,
                 "pressure_pct": round(group.pressure / group.moves * 100, 1), "avg_time_spent": group.average()}
                for number, group in sorted(numbers.items())
            ],
        }
