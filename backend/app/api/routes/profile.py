from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
	TEXT_PATTERN,
	LookupKey,
	PageNumber,
	get_current_user,
	get_current_user_completed,
	get_optional_current_user,
	get_token_payload,
)
from app.core.limiter import limiter
from app.db.models.forum import User
from app.db.session import get_async_session
from app.features.profile.services import profile_service, review_service
from app.models.forum_schemas import (
	AccountWithdrawRequest,
	MeResponse,
	MyCommentListResponse,
	MyPostListResponse,
	ProfileUpdateRequest,
	ReviewIndexItem,
	ReviewIndexRequest,
	SavedAnalyzedGameCreateRequest,
	SavedAnalyzedGameDetail,
	SavedAnalyzedGameItem,
	SavedAnalyzedGameListResponse,
	SignupEmailCodeVerify,
	SignupRequest,
	UploadResponse,
	UserPublicProfileResponse,
)
from app.models.profile_reviews import AnalysisReport, BrilliantCardList
from app.models.schemas import Platform


async def _private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(dependencies=[Depends(_private_response)])


@router.get("/me", response_model=MeResponse)
async def get_me(
	me: User = Depends(get_current_user),
	db: AsyncSession = Depends(get_async_session),
):
	return await profile_service.get_me_handler(me=me, db=db)


@router.post("/signup/email-code/request")
@limiter.limit("5/minute")
async def request_signup_email_code(
	request: Request,
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
):
	return await profile_service.request_signup_email_code_handler(
		request=request,
		db=db,
		me=me,
	)


@router.post("/signup/email-code/verify", response_model=MeResponse)
@limiter.limit("30/minute")
async def verify_signup_email_code(
	request: Request,
	payload: SignupEmailCodeVerify,
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
):
	return await profile_service.verify_signup_email_code_handler(
		request=request,
		payload=payload,
		db=db,
		me=me,
	)


@router.post("/signup", response_model=MeResponse)
@limiter.limit("10/minute")
async def complete_signup(
	request: Request,
	payload: SignupRequest,
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
):
	return await profile_service.complete_signup_handler(
		request=request,
		payload=payload,
		db=db,
		me=me,
	)


@router.patch("/me/profile", response_model=MeResponse)
@limiter.limit("20/minute")
async def update_my_profile(
    request: Request,
    payload: ProfileUpdateRequest,
    claims: Annotated[dict, Depends(get_token_payload)],
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user_completed),
):
    return await profile_service.update_my_profile_handler(
        request=request,
        payload=payload,
        claims=claims,
        db=db,
        me=me,
    )


@router.post("/me/withdraw", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/hour")
async def withdraw_my_account(
	request: Request,
	payload: AccountWithdrawRequest,
	claims: Annotated[dict, Depends(get_token_payload)],
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
):
	await profile_service.withdraw_my_account_handler(
		request=request,
		payload=payload,
		claims=claims,
		db=db,
		me=me,
	)
	return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/posts", response_model=MyPostListResponse)
async def get_my_posts(
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user_completed),
    page: PageNumber = 1,
    page_size: int = Query(10, ge=1, le=50),
    forum_only: bool = False,
    q: str | None = Query(None, max_length=100, pattern=TEXT_PATTERN),
):
    return await profile_service.get_my_posts_handler(
        db=db,
        me=me,
        page=page,
        page_size=page_size,
        forum_only=forum_only,
        q=q,
    )


@router.get("/me/comments", response_model=MyCommentListResponse)
async def get_my_comments(
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user_completed),
    page: PageNumber = 1,
    page_size: int = Query(10, ge=1, le=50),
):
    return await profile_service.get_my_comments_handler(
        db=db,
        me=me,
        page=page,
        page_size=page_size,
    )


@router.post("/me/analyzed-games", response_model=SavedAnalyzedGameItem)
@limiter.limit("60/minute")
async def save_my_analyzed_game(
	request: Request,
	payload: SavedAnalyzedGameCreateRequest,
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
):
	return await profile_service.save_analyzed_game_handler(
		request=request,
		payload=payload,
		db=db,
		me=me,
	)


@router.get("/me/analyzed-games", response_model=SavedAnalyzedGameListResponse)
@limiter.limit("60/minute")
async def get_my_analyzed_games(
	request: Request,
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
	page: PageNumber = 1,
	page_size: int = Query(10, ge=1, le=50),
	q: str | None = Query(None, max_length=100, pattern=TEXT_PATTERN),
	depth: int | None = Query(None, ge=1, le=99),
):
	return await profile_service.get_my_analyzed_games_handler(
		db=db,
		me=me,
		page=page,
		page_size=page_size,
		q=q,
		depth=depth,
	)


@router.post("/me/review-index", response_model=list[ReviewIndexItem])
@limiter.limit("60/minute")
async def get_my_review_index(
    request: Request,
    payload: ReviewIndexRequest,
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user),
):
    return await review_service.review_index(db, me.id, payload)


@router.get("/me/analyzed-games/{saved_game_id}", response_model=SavedAnalyzedGameDetail)
@limiter.limit("60/minute")
async def get_my_analyzed_game(
    request: Request,
    saved_game_id: str,
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user),
):
    return await profile_service.get_my_analyzed_game_handler(db=db, me=me, saved_game_id=saved_game_id)


@router.get("/me/analysis-report", response_model=AnalysisReport)
@limiter.limit("60/minute")
async def get_my_analysis_report(
    request: Request,
    platform: Platform | None = None,
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user_completed),
):
    return await review_service.get_report(db, me, platform)


@router.get("/me/brilliant-cards", response_model=BrilliantCardList)
@limiter.limit("60/minute")
async def get_my_brilliant_cards(
    request: Request,
    db: AsyncSession = Depends(get_async_session),
    me: User = Depends(get_current_user_completed),
    page: PageNumber = 1,
    page_size: int = Query(12, ge=1, le=50),
):
    return await review_service.list_cards(db, me.id, page, page_size)


@router.get("/users/{user_id}/brilliant-cards", response_model=BrilliantCardList)
@limiter.limit("60/minute")
async def get_public_brilliant_cards(
    request: Request,
    user_id: LookupKey,
    db: AsyncSession = Depends(get_async_session),
    page: PageNumber = 1,
    page_size: int = Query(12, ge=1, le=50),
):
    return await profile_service.get_public_cards_handler(db=db, user_id=user_id, page=page, page_size=page_size)


@router.delete("/me/analyzed-games/{saved_game_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute")
async def delete_my_analyzed_game(
	request: Request,
	saved_game_id: str,
	db: AsyncSession = Depends(get_async_session),
	me: User = Depends(get_current_user),
):
	await profile_service.delete_my_analyzed_game_handler(
		request=request,
		saved_game_id=saved_game_id,
		db=db,
		me=me,
	)
	return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/users/{user_id}", response_model=UserPublicProfileResponse)
@limiter.limit("60/minute")
async def get_user_public_profile(
    request: Request,
    user_id: LookupKey,
    db: AsyncSession = Depends(get_async_session),
    me: User | None = Depends(get_optional_current_user),
    posts_page: PageNumber = 1,
    posts_page_size: int = Query(10, ge=1, le=50),
    comments_page: PageNumber = 1,
    comments_page_size: int = Query(10, ge=1, le=50),
):
    return await profile_service.get_user_public_profile_handler(
        request=request,
        user_id=user_id,
        db=db,
        me=me,
        posts_page=posts_page,
        posts_page_size=posts_page_size,
        comments_page=comments_page,
        comments_page_size=comments_page_size,
    )


@router.post("/upload", response_model=UploadResponse)
@limiter.limit("20/minute")
async def upload_forum_image(
	request: Request,
	file: UploadFile = File(...),
	me: User = Depends(get_current_user_completed),
):
	return await profile_service.upload_forum_image_handler(
		request=request,
		file=file,
		me=me,
	)
