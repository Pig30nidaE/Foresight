import { isAxiosError } from "axios";
import api from "@/shared/lib/api";
import { isNetworkFailure } from "@/shared/lib/apiErrorDetail";
import type { Platform } from "@/shared/types";
import type {
  AnalysisReport,
  BrilliantCard,
  MeProfile,
  ProfileCommentItem,
  ProfilePostItem,
  SavedAnalyzedGameDetail,
  SavedAnalyzedGameItem,
  UserPublicProfile,
} from "@/features/user-profile/types";

const authHeaders = (token?: string) =>
  token ? { Authorization: `Bearer ${token}` } : undefined;

export type PaginatedProfileList<T> = {
  items: T[];
  total: number;
};

export type PublicProfileQuery = {
  posts_page: number;
  posts_page_size: number;
  comments_page: number;
  comments_page_size: number;
};

export type WithdrawReasonCode =
  | "privacy_concern"
  | "low_usage"
  | "service_quality"
  | "bugs_or_performance"
  | "moving_to_other_service"
  | "other";

export type SaveAnalyzedGamePayload = {
  game_id: string;
  label: string;
  depth: number;
  dashboard_href?: string | null;
};

export const getMeProfile = async (token: string, signal?: AbortSignal): Promise<MeProfile> => {
  const { data } = await api.get<MeProfile>("/me", {
    headers: authHeaders(token), signal,
  });
  return data;
};

export const getMyPosts = async (
  token: string,
  page: number,
  pageSize: number,
  filters?: { forumOnly?: boolean; q?: string; signal?: AbortSignal },
): Promise<PaginatedProfileList<ProfilePostItem>> => {
  const { data } = await api.get<PaginatedProfileList<ProfilePostItem>>("/me/posts", {
    params: { page, page_size: pageSize, forum_only: filters?.forumOnly, q: filters?.q?.trim() || undefined },
    headers: authHeaders(token), signal: filters?.signal,
  });
  return data;
};

export const getMyComments = async (
  token: string,
  page: number,
  pageSize: number,
  signal: AbortSignal,
): Promise<PaginatedProfileList<ProfileCommentItem>> => {
  const { data } = await api.get<PaginatedProfileList<ProfileCommentItem>>("/me/comments", {
    params: { page, page_size: pageSize },
    headers: authHeaders(token), signal,
  });
  return data;
};

export const saveMyAnalyzedGame = async (
  token: string,
  payload: SaveAnalyzedGamePayload,
): Promise<SavedAnalyzedGameItem> => {
  const { data } = await api.post<SavedAnalyzedGameItem>("/me/analyzed-games", payload, {
    headers: authHeaders(token),
  });
  return data;
};

export const getMyAnalyzedGames = async (
  token: string,
  page: number,
  pageSize: number,
  q: string,
  depth: number | undefined,
  signal: AbortSignal,
): Promise<PaginatedProfileList<SavedAnalyzedGameItem>> => {
  const { data } = await api.get<PaginatedProfileList<SavedAnalyzedGameItem>>("/me/analyzed-games", {
    params: {
      page,
      page_size: pageSize,
      ...(q && q.trim() ? { q: q.trim() } : {}),
      ...(typeof depth === "number" ? { depth } : {}),
    },
    headers: authHeaders(token), signal,
  });
  return data;
};

export type ReviewIndexItem = Pick<SavedAnalyzedGameItem, "game_id" | "color" | "accuracy">;

export async function getMyReviewIndex(
  token: string, platform: Platform, username: string, gameIds: string[], signal: AbortSignal,
): Promise<ReviewIndexItem[]> {
  const { data } = await api.post<ReviewIndexItem[]>("/me/review-index",
    { platform, username, game_ids: gameIds }, { signal, headers: authHeaders(token) });
  return data;
}

export const getMyAnalyzedGame = async (
  token: string,
  savedGameId: string,
  signal?: AbortSignal,
): Promise<SavedAnalyzedGameDetail> => {
  const { data } = await api.get<SavedAnalyzedGameDetail>(`/me/analyzed-games/${encodeURIComponent(savedGameId)}`, {
    headers: authHeaders(token), signal,
  });
  return data;
};

export const getMyAnalysisReport = async (
  token: string,
  platform?: Platform,
  signal?: AbortSignal,
): Promise<AnalysisReport> => {
  const { data } = await api.get<AnalysisReport>("/me/analysis-report", {
    params: { platform },
    signal,
    headers: authHeaders(token),
  });
  return data;
};

export const getMyBrilliantCards = async (
  token: string,
  page: number,
  pageSize: number,
  signal: AbortSignal,
): Promise<PaginatedProfileList<BrilliantCard>> => {
  const { data } = await api.get<PaginatedProfileList<BrilliantCard>>("/me/brilliant-cards", {
    params: { page, page_size: pageSize }, signal,
    headers: authHeaders(token),
  });
  return data;
};

export const getPublicBrilliantCards = async (
  userId: string,
  page: number,
  pageSize: number,
  signal: AbortSignal,
): Promise<PaginatedProfileList<BrilliantCard>> => {
  const { data } = await api.get<PaginatedProfileList<BrilliantCard>>(
    `/users/${encodeURIComponent(userId)}/brilliant-cards`,
    { params: { page, page_size: pageSize }, signal },
  );
  return data;
};

export const deleteMyAnalyzedGame = async (token: string, savedGameId: string): Promise<void> => {
  try {
    await api.delete(`/me/analyzed-games/${encodeURIComponent(savedGameId)}`, { headers: authHeaders(token) });
  } catch (error) {
    if (!isAxiosError(error)) throw error;
    if (error.response?.status === 404) return; // Already removed in another tab.
    if (!isNetworkFailure(error)) throw error;
    // The transaction can commit before the response connection is lost.
    // Check the owner-scoped resource once; never repeat a destructive request.
    try {
      await getMyAnalyzedGame(token, savedGameId);
    } catch (check) {
      if (isAxiosError(check) && check.response?.status === 404) return;
      throw check;
    }
    throw error;
  }
};

export const updateMyProfile = async (
  token: string,
  body: Record<string, unknown>,
): Promise<MeProfile> => {
  const { data } = await api.patch<MeProfile>("/me/profile", body, {
    headers: authHeaders(token),
  });
  return data;
};

export const uploadProfileImage = async (token: string, file: File): Promise<{ url: string }> => {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await api.post<{ url: string }>("/upload", formData, {
    headers: authHeaders(token),
  });
  return data;
};

export const getPublicUserProfile = async (
  userId: string,
  params: PublicProfileQuery,
  signal: AbortSignal,
): Promise<UserPublicProfile> => {
  const { data } = await api.get<UserPublicProfile>(`/users/${encodeURIComponent(userId)}`, {
    params, signal,
  });
  return data;
};

export const withdrawMyAccount = async (
  token: string,
  body: { reason_code: WithdrawReasonCode; additional_feedback?: string | null },
): Promise<void> => {
  await api.post("/me/withdraw", body, {
    headers: authHeaders(token),
  });
};
