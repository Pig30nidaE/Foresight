"""Reduce the engine's ordered, final move stream to player-level review metrics."""
from collections.abc import Iterable
import io
import re

import chess.pgn

from app.features.profile.services.review_proof import ReviewSource
from app.models.profile_reviews import AnalysisReport, ClockBucket, OpeningRecord, ReportDrill
from app.models.schemas import Platform
from app.shared.services.pgn_parser import TIME_CONTROL, clock_tags

REPORT_DAYS = 30
_BUCKETS = ("30+", "10-29", "<10")
_ERRORS = frozenset({"mistake", "miss", "blunder"})
_HIGHLIGHT = {"brilliant": 5, "great": 4, "blunder": 3, "miss": 2, "mistake": 1}


def _clock_bucket(comment: str) -> str | None:
    bucket = None
    for tag, remaining in clock_tags(comment):
        if tag == "clk":
            bucket = "30+" if remaining >= 30 else "10-29" if remaining >= 10 else "<10"
    return bucket


def _time_control(value: str) -> str | None:
    match = TIME_CONTROL.fullmatch(value.strip())
    if not match:
        return None
    return f"{int(match[1]) / 60:g}+{match[2] or '0'}"


def _result(value: str, color: str) -> str | None:
    if value == "1/2-1/2":
        return "draw"
    if value not in ("1-0", "0-1"):
        return None
    return "win" if (value == "1-0") == (color == "white") else "loss"


def _drill(move: dict) -> dict | None:
    if not move["top_moves"]:
        return None
    best = move["top_moves"][0]["pv"]
    if not best or best[0] == move["uci"]:
        return None
    # Show the actual overlooked threat: check by the opponent after the played move.
    played = move["played"]["pv"] if move["played"] else []
    missed_check = False
    if len(played) > 1:
        board = chess.Board(move["fen_after"])
        board.push_uci(played[1])
        missed_check = board.is_check()
    # End on the learner's move, never on an automatically played reply.
    length = min(len(best), 5)
    return {
        "ply": move["halfmove"] + 1, "move_number": move["move_number"],
        "san": move["san"], "tier": move["tier"], "fen": move["fen_before"],
        "solution": best[:length if length % 2 else length - 1], "missed_check": missed_check,
    }


class _ReviewedLine(chess.pgn.GameBuilder):
    # The engine already checked the whole PGN. Its move events, clocks and
    # awards belong to the played line, never an annotated alternative.
    def begin_variation(self):
        return chess.pgn.SKIP


def review_metrics(
    source: ReviewSource, linked_username: str | None, pgn: str, final: dict, moves: list[dict],
) -> tuple[dict, dict | None, list[dict]]:
    """The searched player's history is independent from the linked player's rewards."""
    game = chess.pgn.read_game(io.StringIO(pgn), Visitor=_ReviewedLine)
    linked_color = source.color_for(linked_username)
    color = linked_color or source.perspective
    other = "black" if color == "white" else "white"
    opening = source.opening or (final.get("opening") or {}).get("name")
    summary = {
        "player": source.white if color == "white" else source.black,
        "opponent": source.black if color == "white" else source.white,
        "rating": source.rating_white if color == "white" else source.rating_black,
        "color": color, "opening": opening, "time_class": source.time_class,
        "time_control": _time_control(game.headers.get("TimeControl", "")),
        "result": _result(game.headers["Result"], color),
        "accuracy": final[color]["accuracy"], "opponent_accuracy": final[other]["accuracy"],
        "tier_counts": final[color]["tier_counts"], "highlight_ply": None,
    }
    priority = 0
    report = {"mistakes": 0, "buckets": {key: [0, 0] for key in _BUCKETS}, "drills": []} if linked_color else None
    if report is not None and summary["rating"] is not None:
        change = source.rating_change if color == source.perspective else None
        # A linked opponent's delta can only come from their own signed PGN tag.
        if change is None:
            tag = game.headers.get(f"{color.title()}RatingDiff", "").strip()
            if re.fullmatch(r"[+-]?[0-9]{1,10}", tag):
                change = int(tag)
        if change is not None:
            report["rating_change"] = change
    cards = []
    for node, move in zip(game.mainline(), moves, strict=True):
        if move["color"] != color:
            continue
        tier = move["tier"]
        if _HIGHLIGHT.get(tier, 0) > priority:
            priority = _HIGHLIGHT[tier]
            summary["highlight_ply"] = move["halfmove"] + 1
        if report is None:
            continue
        error = tier in _ERRORS
        bucket = _clock_bucket(node.comment)
        if bucket:
            counts = report["buckets"][bucket]
            counts[0] += 1
            counts[1] += int(error)
        if error:
            report["mistakes"] += 1
            drill = _drill(move)
            if drill:
                report["drills"].append(drill)
        elif tier == "brilliant":
            cards.append({
                "ply": move["halfmove"] + 1, "move_number": move["move_number"], "color": color,
                "san": move["san"], "uci": move["uci"], "fen_before": move["fen_before"],
                "fen_after": move["fen_after"], "opening": opening,
            })
    return summary, report, cards


def analysis_report(rows: Iterable, platform: Platform | None) -> AnalysisReport:
    """Combine one linked review per game, newest played date first."""
    platforms = set()
    rating_pools = set()
    controls = set()
    buckets = {key: ClockBucket(bucket=key) for key in _BUCKETS}
    openings: dict[str, OpeningRecord] = {}
    drills = []
    games = wins = draws = losses = mistakes = checks = 0
    newest_rating = oldest_rating = None
    for row in rows:
        provider, summary, report = row.platform, row.summary, row.report
        games += 1
        won = summary["result"] == "win"
        wins += won
        draws += summary["result"] == "draw"
        losses += summary["result"] == "loss"
        platforms.add(provider)
        controls.add(summary["time_control"])
        rating_pools.add((provider, summary["time_class"]))
        if summary["rating"] is not None:
            if newest_rating is None:
                newest_rating = summary["rating"]
                # Lichess supplies the pre-game rating; Chess.com supplies the
                # post-game rating. Match the record chart's first and last points.
                if provider == Platform.lichess and "rating_change" in report:
                    oldest_rating = newest_rating
                    newest_rating += report["rating_change"]
            else:
                oldest_rating = summary["rating"]
        if summary["opening"]:
            name = summary["opening"].split(":", 1)[0].strip()
            if name not in openings:
                openings[name] = OpeningRecord(name=name)
            openings[name].games += 1
            openings[name].wins += won
        mistakes += report["mistakes"]
        for key, (moves, errors) in report["buckets"].items():
            buckets[key].moves += moves
            buckets[key].mistakes += errors
        if not report["drills"]:
            continue
        game = {
            "saved_game_id": row.id, "game_id": row.game_id, "played_at": row.played_at,
            "opponent": summary["opponent"], "color": summary["color"],
        }
        for drill in report["drills"]:
            checks += drill["missed_check"]
            drills.append(ReportDrill.model_validate(drill | game))
    # Ratings are comparable only within one provider and time class.
    if len(rating_pools) != 1:
        newest_rating = oldest_rating = None
    return AnalysisReport(
        platform=platforms.pop() if len(platforms) == 1 else platform, days=REPORT_DAYS,
        time_control=controls.pop() if len(controls) == 1 else None,
        rating=newest_rating, rating_change=newest_rating - oldest_rating if oldest_rating is not None else None,
        games=games, wins=wins, draws=draws, losses=losses,
        clock_buckets=list(buckets.values()),
        openings=sorted(openings.values(), key=lambda item: (-item.games, item.name)),
        mistakes=mistakes, missed_checks=checks, drills=drills,
    )
