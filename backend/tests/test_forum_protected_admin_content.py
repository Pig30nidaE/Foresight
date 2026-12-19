import pytest

from app.core.config import settings
from app.db.models.forum import Comment, Post, User
from app.features.community.domain.permissions import can_edit, protected_from


@pytest.mark.parametrize("role", ["admin", "moderator", "user"])
def test_staff_cannot_manage_other_protected_content(monkeypatch, role):
    monkeypatch.setattr(settings, "FORUM_PROTECTED_ADMIN_EMAIL", "owner@example.org")
    owner = User(id=1, role="admin", email="Owner@Example.org")
    actor = User(id=2, role=role, email=None)
    for item in (Post(author_id=owner.id), Comment(author_id=owner.id)):
        assert can_edit(owner, item, owner)
        assert not can_edit(actor, item, owner)
        assert not can_edit(None, item, owner)
    assert protected_from(None, owner)
    assert not protected_from(owner, owner)


@pytest.mark.parametrize("role", ["admin", "moderator", "user"])
def test_regular_and_unauthored_content_keep_board_policies(role):
    actor = User(id=1, role=role)
    author = User(id=2)
    for owner in (author, None):
        owner_id = owner.id if owner else None
        for item in (Post(author_id=owner_id), Comment(author_id=owner_id)):
            assert can_edit(actor, item, owner) == (role in ("admin", "moderator"))
        for category in ("patch", "notice"):
            post = Post(author_id=owner_id, board_category=category)
            assert can_edit(actor, post, owner) == (role == "admin")
    assert can_edit(actor, Comment(author_id=actor.id), actor)
