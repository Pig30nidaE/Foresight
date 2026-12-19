import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.db.models.forum import Comment, Post, User
from app.features.community.domain.chess import thumbnail_fen_for_post
from app.features.community.services.forum_service import update_post
from app.features.community.services.saved_articles import save_draft
from app.models.forum_schemas import ArticleDraft, PostUpdate


def test_diagram_uses_requested_ply_even_when_not_the_last_move():
    pgn = "1. e4 e5 2. Nf3 *"
    assert thumbnail_fen_for_post(pgn, None, 0).split()[0].endswith("PPPPPPPP/RNBQKBNR")
    assert thumbnail_fen_for_post(pgn, None, 1).split()[0].endswith("4P3/8/PPPP1PPP/RNBQKBNR")
    assert thumbnail_fen_for_post(pgn, None).split()[0].endswith("5N2/PPPP1PPP/RNBQKB1R")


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
    db.get.side_effect = [post, answer]
    with pytest.raises(HTTPException) as err:
        await update_post(db=db, me=me, post_id=str(post.id), body=PostUpdate(accepted_comment_id=answer.id))
    assert err.value.status_code == (403 if invalid == "moderator" else 404)
    assert post.accepted_comment_id is None
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_saving_a_private_revision_revokes_previous_read_link():
    draft = ArticleDraft(title="Line", body="Public revision")
    item = SimpleNamespace(id=uuid.uuid4(), draft=draft.model_dump(), share_token="old-link")
    db = AsyncMock()
    db.scalar.return_value = item
    draft.body = "Private replacement"
    result = await save_draft(db, User(id=uuid.uuid4()), item.id, draft)
    assert item.share_token is None
    assert result["share_token"] is None
    assert item.draft["body"] == "Private replacement"
