from app.db.models.forum import Comment, Post, User
from app.shared.protected_admin import is_protected_admin_email


def is_admin(user: User) -> bool:
    return (user.role or "").strip().lower() == "admin"


def can_moderate(user: User) -> bool:
    return (user.role or "").strip().lower() in ("admin", "moderator")


def protected_from(actor: User | None, author: User | None) -> bool:
    return (
        author is not None and is_protected_admin_email(author.email)
        and not (actor is not None and actor.id == author.id and is_admin(actor))
    )


def can_edit(actor: User | None, item: Post | Comment, author: User | None) -> bool:
    if actor is None:
        return False
    if isinstance(item, Post) and item.board_category in ("notice", "patch") and not is_admin(actor):
        return False
    if actor.id == item.author_id:
        return not protected_from(actor, actor)
    return can_moderate(actor) and not protected_from(actor, author)
