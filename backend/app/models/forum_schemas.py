import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.models.profile_reviews import ChesscomUsername, CountryCode, LichessUsername, ProfileCustomization
from app.models.schemas import GameResult, Platform, StoredText


class AuthorOut(BaseModel):
    id: uuid.UUID | None = None
    public_id: str
    display_name: str
    avatar_url: str | None = None
    role: str = "user"

    model_config = {"from_attributes": True}


BoardKind = Literal["notice", "patch", "question", "free"]
PaperKind = Literal["research", "insight"]
PaperTopic = Literal["tactics", "strategy", "opening", "endgame"]


class PaperSummary(BaseModel):
    kind: PaperKind = "research"
    topic: PaperTopic | None = None
    abstract: StoredText = Field("", max_length=2000)
    opening: StoredText = Field("", max_length=150)
    ply: int | None = Field(None, ge=0, le=10000)


class Paper(PaperSummary):
    discussion: str = Field("", max_length=36, pattern=r"^[a-zA-Z0-9_-]*$")
    notes: dict[Annotated[str, Field(pattern=r"^\d{1,5}$")], Annotated[StoredText, Field(max_length=1000)]] = Field(
        default_factory=dict, max_length=400,
    )
    variation: StoredText = Field("", max_length=2000)
    variation_ply: int = Field(0, ge=0, le=10000)


class PostListItem(BaseModel):
    id: uuid.UUID
    public_id: str
    title: str
    body_preview: str
    created_at: datetime
    updated_at: datetime
    board_category: str | None = None
    paper: PaperSummary | None = None
    author: AuthorOut
    comment_count: int
    like_count: int
    liked_by_me: bool = False
    has_pgn: bool = False
    has_fen: bool = False
    thumbnail_fen: str | None = None
    thumbnail_image_url: str | None = None
    pgn_text: str | None = Field(None, max_length=200_000)


class PostListResponse(BaseModel):
    items: list[PostListItem]
    next_cursor: str | None = None
    next_page: int | None = None
    counts: dict[str, int] | None = None


class CommentOut(BaseModel):
    id: uuid.UUID
    body: str
    revision: str | None = None
    created_at: datetime
    parent_comment_id: uuid.UUID | None = None
    author: AuthorOut
    can_edit: bool = False

    model_config = {"from_attributes": True}


class PostDetail(BaseModel):
    id: uuid.UUID
    public_id: str
    title: str
    body: str
    paper: Paper | None = None
    accepted_comment_id: uuid.UUID | None = None
    bookmark_id: uuid.UUID | None = None
    pgn_text: str | None = None
    fen_initial: str | None = None
    board_annotations: dict[str, Any] | None = None
    board_category: str | None = None
    thumbnail_image_url: str | None = None
    created_at: datetime
    updated_at: datetime
    author: AuthorOut
    comment_count: int
    like_count: int
    liked_by_me: bool = False
    comments: list[CommentOut]
    can_edit: bool = False


class PostAttachment(BaseModel):
    pgn_text: StoredText | None = Field(None, max_length=200_000)
    fen_initial: StoredText | None = Field(None, max_length=120)
    board_annotations: dict[str, Any] | None = None
    thumbnail_image_url: StoredText | None = Field(None, max_length=2048)
    paper: Paper | None = None

    @field_validator("paper")
    @classmethod
    def validate_note_keys(cls, value: Paper | None) -> Paper | None:
        # Constrain new writes without making previously stored articles unreadable.
        if value and any(key != str(int(key)) for key in value.notes):
            raise ValueError("Invalid note ply index")
        return value

    @field_validator("pgn_text", "fen_initial", "thumbnail_image_url")
    @classmethod
    def normalize_attachment(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class ArticleDraft(PostAttachment):
    title: StoredText = Field(..., min_length=1, max_length=200, pattern=r"\S")
    body: StoredText = Field("", max_length=50_000)


class PostCreate(ArticleDraft):
    body: StoredText = Field(..., min_length=1, max_length=50_000, pattern=r"\S")
    draft_id: uuid.UUID | None = None
    draft_updated_at: datetime | None = None


class BoardPostCreate(PostCreate):
    kind: BoardKind


class PostUpdate(PostAttachment):
    post_updated_at: datetime | None = None
    title: StoredText | None = Field(None, min_length=1, max_length=200, pattern=r"\S")
    body: StoredText | None = Field(None, min_length=1, max_length=50_000, pattern=r"\S")
    kind: Literal["free", "question"] | None = None
    accepted_comment_id: uuid.UUID | None = None


class SavedArticleOut(BaseModel):
    id: uuid.UUID
    kind: Literal["bookmark", "draft"]
    title: str
    updated_at: datetime
    post_public_id: str | None
    paper: PaperSummary | None
    thumbnail_fen: str | None
    fen_initial: str | None
    thumbnail_image_url: str | None


class SavedArticleList(BaseModel):
    items: list[SavedArticleOut]
    total: int
    drafts: int
    bookmarks: int


class CommentCreate(BaseModel):
    body: StoredText = Field(..., min_length=1, max_length=10_000, pattern=r"\S")
    parent_comment_id: uuid.UUID | None = None


class CommentUpdate(BaseModel):
    body: StoredText = Field(..., min_length=1, max_length=10_000, pattern=r"\S")
    revision: str | None = Field(None, max_length=64)


class UploadResponse(BaseModel):
    url: str
    content_type: str


class SignupRequest(BaseModel):
    display_name: StoredText = Field(..., min_length=2, max_length=50)
    agree_terms: bool


class MeResponse(BaseModel):
    id: uuid.UUID
    public_id: str
    email: str | None = None
    display_name: str
    avatar_url: str | None = None
    role: str
    signup_completed: bool
    profile_public: bool = True
    country_code: str | None = None
    chesscom_username: str | None = None
    lichess_username: str | None = None
    collection_public: bool = False
    collection_count: int = 0
    customization: ProfileCustomization = Field(default_factory=ProfileCustomization)
    display_name_changed_at: datetime | None = None
    display_name_change_available_at: datetime | None = None
    # Another account already uses this email (incomplete signup UX).
    email_conflict: bool = False
    masked_conflict_email: str | None = None
    # OAuth email present but not yet verified (signup incomplete).
    needs_email_verification: bool = False
    email_verified: bool = False


class SignupEmailCodeVerify(BaseModel):
    code: str = Field(..., pattern=r"^[0-9]{6}$")


class ProfileUpdateRequest(BaseModel):
    country_code: CountryCode | None = None
    chesscom_username: ChesscomUsername | None = None
    lichess_username: LichessUsername | None = None
    collection_public: bool | None = None
    customization: ProfileCustomization | None = None
    display_name: StoredText | None = Field(None, min_length=2, max_length=50)
    profile_public: bool | None = None
    # Set to uploaded image URL (e.g. from POST /forum/upload). Omit for no change.
    avatar_url: StoredText | None = Field(None, max_length=2048)
    # Use site default image (frontend); clears DB URL and stops OAuth overwrite.
    use_site_default_avatar: bool | None = None
    # Restore avatar from OAuth claims in the current JWT.
    restore_oauth_avatar: bool | None = None


class AccountWithdrawRequest(BaseModel):
    reason_code: Literal[
        "privacy_concern",
        "low_usage",
        "service_quality",
        "bugs_or_performance",
        "moving_to_other_service",
        "other",
    ]
    additional_feedback: StoredText | None = Field(None, max_length=2000)


class SavedAnalyzedGameCreateRequest(BaseModel):
    game_id: StoredText = Field(..., min_length=1, max_length=120)
    label: StoredText = Field(..., min_length=1, max_length=300)
    depth: int = Field(..., ge=1, le=99)
    dashboard_href: StoredText | None = Field(None, max_length=1024)


class ReviewIndexRequest(BaseModel):
    platform: Platform
    username: StoredText = Field(min_length=1, max_length=100)
    # One provider page and an optional pinned historical game.
    game_ids: list[Annotated[StoredText, Field(min_length=1, max_length=120)]] = Field(min_length=1, max_length=101)


class ReviewIndexItem(BaseModel):
    game_id: str
    color: Literal["white", "black"] | None
    accuracy: float | None


class SavedAnalyzedGameItem(BaseModel):
    id: uuid.UUID
    game_id: str
    label: str
    depth: int
    dashboard_href: str | None = None
    analyzed_at: datetime
    platform: Platform | None = None
    played_at: datetime | None = None
    opponent: str | None = None
    color: Literal["white", "black"] | None = None
    opening: str | None = None
    time_control: str | None = None
    result: GameResult | None = None
    accuracy: float | None = None
    has_pgn: bool = False


class SavedAnalyzedGameDetail(SavedAnalyzedGameItem):
    pgn: str | None
    review_proof: str | None
    opponent_accuracy: float | None
    highlight_ply: int | None


class SavedAnalyzedGameListResponse(BaseModel):
    items: list[SavedAnalyzedGameItem]
    total: int = 0


class MyPostListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    public_id: str
    title: str
    body_preview: str = Field(validation_alias=AliasChoices("body_preview", "body"))
    created_at: datetime
    updated_at: datetime
    board_category: str | None = None
    thumbnail_image_url: str | None = None
    thumbnail_fen: str | None = None
    paper: PaperSummary | None = None
    fen_initial: str | None = None
    pgn_text: str | None = None

    @field_validator("body_preview")
    @classmethod
    def preview(cls, body: str) -> str:
        return body if len(body) <= 280 else body[:280] + "…"


class MyPostListResponse(BaseModel):
    items: list[MyPostListItem]
    total: int = 0


class MyCommentListItem(BaseModel):
    id: uuid.UUID
    body: str
    created_at: datetime
    post_id: uuid.UUID
    post_public_id: str
    post_title: str
    post_board_category: str | None = None


class MyCommentListResponse(BaseModel):
    items: list[MyCommentListItem]
    total: int = 0


class UserPublicProfileResponse(BaseModel):
    customization: ProfileCustomization = Field(default_factory=ProfileCustomization)
    collection_public: bool = False
    collection_count: int | None = None
    id: uuid.UUID
    public_id: str
    display_name: str
    avatar_url: str | None = None
    profile_public: bool
    # True when the viewer may see posts and comments (public profile or viewing own profile).
    activity_visible: bool
    posts: list[MyPostListItem] = []
    comments: list[MyCommentListItem] = []
    posts_total: int = 0
    comments_total: int = 0


class ReportCreate(BaseModel):
    post_id: uuid.UUID | None = None
    comment_id: uuid.UUID | None = None
    reason: StoredText = Field(..., min_length=5, max_length=500)


class ModerationRequest(BaseModel):
    reason: StoredText = Field(..., min_length=3, max_length=500)


