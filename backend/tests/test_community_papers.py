import base64
import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.db.models.forum import Comment, Post, User
from app.features.community.domain.chess import thumbnail_fen_for_post, validate_fen_optional, validate_pgn_optional
from app.features.community.services.forum_read_service import _decode_cursor, _encode_cursor, _ordered_threaded_comments
from app.features.community.services.forum_service import delete_comment, delete_post, update_comment, update_post
from app.features.community.services.saved_articles import save_draft
from app.models.forum_schemas import ArticleDraft, CommentCreate, CommentUpdate, PostUpdate


def test_cursor_round_trip_keeps_tie_breaker_and_rejects_invalid_shapes():
    key = (datetime.now(timezone.utc), uuid.uuid4())
    assert _decode_cursor(_encode_cursor(*key)) == key
    for payload in ([], {}, {"t": 30, "i": False}, {"t": "2025-01-02", "i": str(key[1])},
                    {"t": key[0].isoformat(), "i": []}):
        cursor = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
        with pytest.raises(HTTPException) as failure:
            _decode_cursor(cursor)
        assert failure.value.status_code == 400


def test_threads_keep_visible_replies_after_moderation_and_sort_within_each_parent():
    def comment(n, parent=None, *, hidden=False, deleted=False):
        return SimpleNamespace(id=n, created_at=n, parent_comment_id=parent, is_hidden=hidden,
                               deleted_at=n if deleted else None)

    comments = [comment(8, 3), comment(3, hidden=True), comment(7, 2), comment(5, 2, hidden=True),
                comment(2), comment(9, 4), comment(6, 2), comment(4, deleted=True), comment(1)]
    assert [c.id for c in _ordered_threaded_comments(comments)] == [1, 2, 6, 7, 8, 9]


def test_diagram_editor_accepts_partial_positions_but_not_lossy_fen():
    for fen in ("8/8/8/8/8/8/8/8 w - - 0 1", "8/8/8/3k4/8/8/8/8 b - - 0 5",
                "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 27"):
        validate_fen_optional(fen)
        assert thumbnail_fen_for_post(None, fen) == fen
    for invalid in ("not a fen", "7/8/8/8/8/8/8/8 w - - 0 1", "8/8/8/8/8/8/8/KK6 w - - 0 1",
                    "8/8/8/8/8/8/8/8 w KK - 0 1", "8/8/8/8/8/8/8/8 w - a3 0 1",
                    "8/8/8/8/8/8/8/8 b - - 0 0"):
        with pytest.raises(ValueError):
            validate_fen_optional(invalid)


def test_diagrams_follow_only_the_main_line_including_setup_positions():
    start = "4k3/8/8/8/8/8/p7/4K3 b - - 0 34"
    pgn = f'[SetUp "1"]\n[FEN "{start}"]\n\n34... a1=N (34... a1=Q+) 35. Kd2 *'
    validate_pgn_optional(pgn)
    assert thumbnail_fen_for_post(pgn, None, 0) == start
    assert thumbnail_fen_for_post(pgn, None, 1) == "4k3/8/8/8/8/8/8/n3K3 w - - 0 35"
    assert thumbnail_fen_for_post(pgn, None, 50) == "4k3/8/8/8/8/8/3K4/n7 b - - 1 35"
    assert thumbnail_fen_for_post(pgn, None) == thumbnail_fen_for_post(pgn, None, 2)


@pytest.mark.parametrize("pgn", [
    "1. e4 e5 2. d5 *", "1. e4 e5 (1... c5 2. e7) *", "1. e4 *\n\n1. d4 *",
    "1. e4 {missing end", "1. e4 (1. d4", "1. e4 () e5 *", "1. e4 ) e5 *",
    "1. e4 * e5 *", "1. e4 stray words e5 *", "not a game", "???",
    "1. e4 e5 2.", "1. e4 (1. d4 1... ) *", "1. e4 e5 2. {note} *",
    '[White "A"][Black "B"]\n\n1. e4 *', '[White "A"] 1. e4 *',
])
def test_do_not_publish_a_partial_game_on_a_parse_error(pgn):
    with pytest.raises(ValueError):
        validate_pgn_optional(pgn)


@pytest.mark.parametrize("newline", ["\r", "\r\n", "\n"])
def test_line_comments_do_not_hide_the_next_move_or_another_game(newline):
    pgn = newline.join(['[Event "Study"]', '', '1. e4 ; comment', '1... c5 *'])
    validate_pgn_optional(pgn)
    assert thumbnail_fen_for_post(pgn, None) == thumbnail_fen_for_post("1. e4 c5 *", None)
    with pytest.raises(ValueError):
        validate_pgn_optional(pgn + newline + "1. d4 *")


def test_brackets_escaped_quotes_and_windows_line_endings_in_headers_are_not_extra_tags():
    pgn = '[Event "Match [A] \\"Open\\""] \r\n[White "김"]\r\n\r\n1.e4 *'
    validate_pgn_optional(pgn)
    assert thumbnail_fen_for_post(pgn, None) == thumbnail_fen_for_post("1. e4 *", None)


def test_annotation_punctuation_is_not_part_of_the_move_tree():
    pgn = ('[Event "Round (2)"]\n\n1.e4!? {not a move (1... d4 *\nsecond line} e5 '
           '(1...c5 $1 2.Nf3 (2.Nc3)) ; ignored )\n2.Nf3 * {end}')
    validate_pgn_optional(pgn)
    assert thumbnail_fen_for_post(pgn, None) == thumbnail_fen_for_post("1. e4 e5 2. Nf3 *", None)


def test_diagram_uses_requested_ply_even_when_not_the_last_move():
    pgn = "1. e4 e5 2. Nf3 *"
    assert thumbnail_fen_for_post(pgn, None, 0).split()[0].endswith("PPPPPPPP/RNBQKBNR")
    assert thumbnail_fen_for_post(pgn, None, 1).split()[0].endswith("4P3/8/PPPP1PPP/RNBQKBNR")
    assert thumbnail_fen_for_post(pgn, None).split()[0].endswith("5N2/PPPP1PPP/RNBQKB1R")


def test_published_diagram_follows_edits_to_the_game_or_selected_ply():
    initial = "1. e4 e5 2. Nf3 *"
    revised = "1. e4 c5 2. Nf3 *"
    for game, ply, expected in (
        (initial, 2, "4p3"), (initial, 1, "8"), (revised, 2, "2p5"), (initial, 2, "4p3"),
    ):
        fen = thumbnail_fen_for_post(game, None, ply, published=True)
        assert fen.split("/")[3] == expected
        assert fen == thumbnail_fen_for_post(game, None, ply)


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["other_post", "hidden", "reply", "moderator"])
async def test_only_question_author_can_accept_a_visible_root_answer_from_this_question(invalid):
    me = User(id=uuid.uuid4(), role="moderator" if invalid == "moderator" else "user")
    post = Post(id=uuid.uuid4(), author_id=uuid.uuid4() if invalid == "moderator" else me.id, board_category="question")
    answer = Comment(
        id=uuid.uuid4(), post_id=uuid.uuid4() if invalid == "other_post" else post.id,
        parent_comment_id=uuid.uuid4() if invalid == "reply" else None, is_hidden=invalid == "hidden",
    )
    db = AsyncMock()
    records = {(Post, post.id): post, (Comment, answer.id): answer, (User, post.author_id): User(id=post.author_id)}
    db.get.side_effect = lambda model, key, **_: records[model, key]
    with pytest.raises(HTTPException) as err:
        await update_post(db=db, me=me, post_id=str(post.id), body=PostUpdate(accepted_comment_id=answer.id))
    assert err.value.status_code == (403 if invalid == "moderator" else 404)
    assert post.accepted_comment_id is None
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["edit", "unaccept", "delete"])
async def test_an_old_tab_cannot_replace_a_newer_publication(action):
    me = User(id=uuid.uuid4(), role="user")
    current = datetime(2026, 1, 1, 1, tzinfo=timezone.utc)
    old = current.replace(hour=0)
    accepted = uuid.uuid4()
    post = Post(id=uuid.uuid4(), author_id=me.id, board_category="question", updated_at=current,
                title="Newer title", accepted_comment_id=accepted)
    db = AsyncMock()
    db.get.return_value = post
    with pytest.raises(HTTPException) as err:
        if action == "delete":
            await delete_post(db=db, me=me, post_id=str(post.id), expected=old)
        else:
            patch = {"accepted_comment_id": None} if action == "unaccept" else {"title": "Stale"}
            await update_post(db=db, me=me, post_id=str(post.id), body=PostUpdate(post_updated_at=old, **patch))
    assert err.value.status_code == 409
    assert (post.title, post.accepted_comment_id, post.deleted_at) == ("Newer title", accepted, None)
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["edit", "delete"])
@pytest.mark.parametrize(("case", "expected"), [
    ("post_hidden", 404), ("comment_hidden", 404), ("deleted", 404), ("other_author", 403), ("stale", 409),
])
async def test_comment_change_requires_a_visible_current_revision(action, case, expected):
    me = User(id=uuid.uuid4(), role="user")
    comment = Comment(id=uuid.uuid4(), author_id=uuid.uuid4() if case == "other_author" else me.id,
                      body="갱신된 댓글", is_hidden=case == "comment_hidden",
                      deleted_at=datetime.now(timezone.utc) if case == "deleted" else None)
    deleted_at = comment.deleted_at
    db = AsyncMock()
    db.scalar.return_value = None if case == "post_hidden" else uuid.uuid4()
    db.get.return_value = comment
    stale = Comment(body="이전 댓글").revision
    with pytest.raises(HTTPException) as err:
        if action == "delete":
            await delete_comment(db=db, me=me, comment_id=str(comment.id), expected=stale)
        else:
            await update_comment(db=db, me=me, comment_id=str(comment.id), body=CommentUpdate(body="수정", revision=stale))
    assert err.value.status_code == expected
    assert (comment.body, comment.deleted_at) == ("갱신된 댓글", deleted_at)
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("schema", [CommentCreate, CommentUpdate])
def test_whitespace_cannot_be_published_as_an_empty_comment(schema):
    with pytest.raises(ValueError):
        schema(body=" \n　\t")


@pytest.mark.asyncio
async def test_saving_a_private_revision_revokes_previous_read_link():
    draft = ArticleDraft(title="Line", body="Public revision")
    item = SimpleNamespace(id=uuid.uuid4(), draft=draft.model_dump(), share_token="old-link", updated_at=datetime.now(timezone.utc))
    db = AsyncMock()
    db.scalar.return_value = item
    draft.body = "Private replacement"
    result = await save_draft(db, User(id=uuid.uuid4()), item.id, draft)
    assert item.share_token is None
    assert result["share_token"] is None
    assert item.draft["body"] == "Private replacement"
