"""Continue an interrupted match from its event log.

Every provider call is independent, so the moves and clocks in the log are all
a match needs. The interrupted turn is asked again from its start: the model
never finished that answer, so the time it took is given back.
"""
from uuid import UUID

import sqlalchemy as sa

from .play import PROMPT_VERSION
from .store import events, matches

# These answers were received and judged, so they keep their cost on the clock.
_ANSWERED = (None, "format", "illegal", "provider_output_limit")


class CannotResume(Exception):
    pass


def progress(log) -> dict | None:
    """Played moves, clocks, time spent on each side's last move, attempts and restarts on this move, from (type, ply, data) rows in order."""
    moves, reviewed = [], set()
    clock, calls, errors = None, 0, []
    asked, restarts, illegal_move, ambiguous_move = False, 0, None, None
    spent, turn_ply, turn_clock = {}, 0, None
    for kind, ply, data in log:
        if kind == "turn":
            asked = True
            clock = data.get("clock_ms", clock)
            if ply != turn_ply:  # a retry belongs to the turn it started in
                turn_ply, turn_clock = ply, clock
        elif kind == "attempt" and data.get("error") in _ANSWERED:
            clock = data.get("clock_ms", clock)
            calls += 1  # a lost request does not use up the match's budget
            errors.append(data["error"])
            illegal_move, ambiguous_move = data.get("illegal_move"), data.get("ambiguous_move")
        elif kind == "move":
            if ply != len(moves) + 1:
                raise CannotResume("수순 기록이 이어지지 않아 이어 둘 수 없습니다.")
            moves.append(data["uci"])
            if clock and data.get("color"):
                side = data["color"]
                spent[side] = turn_clock[side] - clock[side] if turn_ply == ply and turn_clock else 0
            errors, restarts = [], 0
        elif kind == "resumed":
            restarts += data.get("reason") == "worker_restart"
        elif kind == "review_error" or kind == "review" and data.get("stage") == "final":
            reviewed.add(ply)
    if not asked and not moves:
        return None
    return {"moves": moves, "clock_ms": clock, "calls": calls, "errors": errors, "reviewed": reviewed,
            "restarts": restarts, "spent_ms": spent, "illegal_move": illegal_move,
            "ambiguous_move": ambiguous_move}


async def load(conn, key: UUID) -> dict | None:
    rows = await conn.execute(sa.select(events.c.type, events.c.ply, events.c.data)
                              .where(events.c.match_id == key, events.c.type != "summary").order_by(events.c.seq))
    return progress(rows.all())


async def resume(conn, key: UUID) -> None:
    """Queue an interrupted match again under the same ID. The worker continues it."""
    row = (await conn.execute(sa.select(matches).where(matches.c.id == key).with_for_update())).one_or_none()
    if row is None:
        raise LookupError(key)
    if row.status != "interrupted":
        raise CannotResume("중단된 경기만 이어 둘 수 있습니다.")
    if row.config.get("settings", {}).get("prompt_version", PROMPT_VERSION) != PROMPT_VERSION:
        raise CannotResume("모델에 보내는 질문이 바뀌어 이어 둘 수 없습니다. 처음부터 다시 두세요.")
    if await conn.scalar(sa.select(sa.literal(True)).where(
            matches.c.study_id == row.study_id, matches.c.config["replaces"].astext == str(key)).limit(1)):
        raise CannotResume("이미 처음부터 다시 둔 경기입니다.")
    await load(conn, key)
    # "finished" must stay a match's last event, so the old ending becomes a
    # "resumed" marker in its place. Its reason, clocks and time are all kept.
    await conn.execute(events.update().where(events.c.match_id == key, events.c.seq == row.last_seq,
                                             events.c.type == "finished").values(type="resumed"))
    await conn.execute(matches.update().where(matches.c.id == key).values(status="queued"))
