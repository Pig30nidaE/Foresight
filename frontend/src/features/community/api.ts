import api from "@/shared/lib/api";

const authHeaders = (token?: string) =>
  token ? { Authorization: `Bearer ${token}` } : undefined;

export type BoardKind = "notice" | "patch" | "question" | "free";
export type PaperKind = "research" | "insight";
export type PaperTopic = "tactics" | "strategy" | "opening" | "endgame";

export type PaperSummary = {
  kind: PaperKind;
  topic: PaperTopic | null;
  abstract: string;
  opening: string;
  ply: number | null;
};

export type Paper = PaperSummary & {
  discussion: string;
  notes: Record<string, string>;
  variation: string;
  variation_ply: number;
};

export type CommunityAuthor = {
  id: string;
  public_id: string;
  display_name: string;
  role?: string;
  avatar_url?: string | null;
};

export type ForumPostItem = {
  id: string;
  public_id: string;
  title: string;
  body_preview: string;
  author: CommunityAuthor;
  created_at: string;
  like_count: number;
  comment_count: number;
  thumbnail_fen?: string | null;
  thumbnail_image_url?: string | null;
  has_pgn?: boolean;
  has_fen?: boolean;
  pgn_text?: string | null;
  board_category?: BoardKind | null;
  paper?: PaperSummary | null;
};

export type ForumPostListResponse = {
  counts?: Record<string, number> | null;
  items: ForumPostItem[];
  next_cursor: string | null;
  next_page?: number | null;
};

export type ForumCommentItem = {
  id: string;
  body: string;
  created_at: string;
  parent_comment_id?: string | null;
  author: CommunityAuthor;
} & ({ can_edit: true; revision: string } | { can_edit: false; revision: null });

export type ForumPostDetail = {
  id: string;
  public_id: string;
  title: string;
  body: string;
  pgn_text: string | null;
  fen_initial: string | null;
  board_annotations?: unknown;
  paper?: Paper | null;
  accepted_comment_id: string | null;
  bookmark_id: string | null;
  board_category?: BoardKind | null;
  thumbnail_image_url?: string | null;
  author: CommunityAuthor;
  created_at: string;
  updated_at: string;
  like_count: number;
  comment_count: number;
  liked_by_me: boolean;
  can_edit: boolean;
  comments: ForumCommentItem[];
};

export type ArticleDraft = {
  title: string;
  body: string;
  pgn_text: string | null;
  fen_initial: string | null;
  board_annotations: unknown | null;
  paper: Paper | null;
  thumbnail_image_url: string | null;
};

export type SavedArticle = Pick<ArticleDraft, "title" | "fen_initial" | "thumbnail_image_url"> & {
  id: string;
  kind: "draft" | "bookmark";
  post_public_id: string | null;
  paper: PaperSummary | null;
  thumbnail_fen: string | null;
  updated_at: string;
};

type CreateForumPostPayload = ArticleDraft & { draft_id?: string; draft_updated_at?: string };
type CreateBoardPostPayload = ArticleDraft & { kind: BoardKind };
type UpdateForumPostPayload = (ArticleDraft & { kind?: "question" | "free" }) | { accepted_comment_id: string | null };

export type CreateForumCommentPayload = {
  body: string;
  parent_comment_id?: string;
};


export type CreateForumReportPayload = {
  post_id?: string;
  comment_id?: string;
  reason: string;
};

export const getForumPosts = async (params: Record<string, string | number>, signal: AbortSignal): Promise<ForumPostListResponse> => {
  const { data } = await api.get<ForumPostListResponse>("/forum/posts", { params, signal });
  return data;
};

export const getBoardPosts = async (params: Record<string, string | number>, signal: AbortSignal): Promise<ForumPostListResponse> => {
  const { data } = await api.get<ForumPostListResponse>("/forum/board/posts", { params, signal });
  return data;
};

type SavedPage = { items: SavedArticle[]; total: number; drafts: number; bookmarks: number };

export async function getSavedArticles(
  token: string, page: number, pageSize: number, kind: SavedArticle["kind"] | undefined, q: string, signal: AbortSignal,
) {
  return (await api.get<SavedPage>("/forum/saved", {
    headers: authHeaders(token), signal, params: { page, page_size: pageSize, kind, q: q || undefined },
  })).data;
}

export async function deleteSavedArticle(token: string, id: string, draftUpdatedAt?: string): Promise<void> {
  await api.delete(`/forum/saved/${encodeURIComponent(id)}`, {
    headers: authHeaders(token), params: { draft_updated_at: draftUpdatedAt },
    // A bookmark removed in another tab is already gone. Draft conflicts must remain visible.
    validateStatus: status => status === 204 || (draftUpdatedAt === undefined && status === 404),
  });
}

export async function bookmarkArticle(token: string, postId: string) {
  return (await api.post<{ id: string }>(`/forum/saved/bookmarks/${postId}`, {}, { headers: authHeaders(token) })).data;
}

export type DraftRevision = { id: string; updated_at: string; share_token: string | null };

export async function getArticleDraft(token: string, id: string, signal: AbortSignal) {
  const { data } = await api.get<Omit<DraftRevision, "id"> & { draft: ArticleDraft }>(
    `/forum/saved/drafts/${encodeURIComponent(id)}`, { headers: authHeaders(token), signal },
  );
  const { draft, ...meta } = data;
  return { draft, revision: { id, ...meta } };
}

export async function saveArticleDraft(token: string, draft: ArticleDraft, revision?: DraftRevision) {
  return (await api.post<DraftRevision>("/forum/saved/drafts", draft, {
    headers: authHeaders(token), params: { draft_id: revision?.id, draft_updated_at: revision?.updated_at },
  })).data;
}

export async function shareArticleDraft(token: string, revision: DraftRevision, enabled: boolean) {
  return (await api.put<DraftRevision>(`/forum/saved/drafts/${encodeURIComponent(revision.id)}/share`, null, {
    headers: authHeaders(token), params: { enabled, draft_updated_at: revision.updated_at },
  })).data;
}

export async function getSharedDraft(token: string, signal: AbortSignal) {
  return (await api.get<{ draft: ArticleDraft; author: string }>(`/forum/shared/${encodeURIComponent(token)}`, { signal })).data;
}

export const createForumPost = async (
  token: string | null | undefined,
  payload: CreateForumPostPayload,
): Promise<{ id: string; public_id?: string }> => {
  const { data } = await api.post<{ id: string; public_id?: string }>("/forum/posts", payload, {
    headers: authHeaders(token ?? undefined),
  });
  return data;
};

export const createBoardPost = async (
  token: string | null | undefined,
  payload: CreateBoardPostPayload,
): Promise<{ id: string; public_id?: string }> => {
  const { data } = await api.post<{ id: string; public_id?: string }>("/forum/board/posts", payload, {
    headers: authHeaders(token ?? undefined),
  });
  return data;
};

export const getForumPostDetail = async (postId: string, signal: AbortSignal, token?: string): Promise<ForumPostDetail> => {
  const { data } = await api.get<ForumPostDetail>(`/forum/posts/${encodeURIComponent(postId)}`, {
    headers: authHeaders(token), signal,
  });
  return data;
};

export const likeForumPost = async (postId: string, token: string): Promise<void> => {
  await api.post(
    `/forum/posts/${postId}/like`,
    {},
    {
      headers: authHeaders(token),
    },
  );
};

export const unlikeForumPost = async (postId: string, token: string): Promise<void> => {
  await api.delete(`/forum/posts/${postId}/like`, {
    headers: authHeaders(token),
  });
};

export const createForumComment = async (
  postId: string,
  token: string | null | undefined,
  payload: CreateForumCommentPayload,
): Promise<{ id: string }> => {
  const { data } = await api.post<{ id: string }>(
    `/forum/posts/${postId}/comments`,
    payload,
    { headers: authHeaders(token ?? undefined) },
  );
  return data;
};

export const updateForumComment = async (commentId: string, token: string, body: string, revision: string): Promise<void> => {
  await api.patch(
    `/forum/comments/${commentId}`,
    { body, revision },
    {
      headers: authHeaders(token),
    },
  );
};

export const deleteForumComment = async (commentId: string, token: string, revision: string): Promise<void> => {
  await api.delete(`/forum/comments/${commentId}`, {
    headers: authHeaders(token), params: { revision },
  });
};

export const createForumReport = async (token: string, payload: CreateForumReportPayload): Promise<void> => {
  await api.post("/forum/reports", payload, {
    headers: authHeaders(token),
  });
};

export const updateForumPost = async (
  postId: string,
  token: string,
  payload: UpdateForumPostPayload & { post_updated_at: string },
): Promise<void> => {
  await api.patch(`/forum/posts/${postId}`, payload, {
    headers: authHeaders(token),
  });
};

export const deleteForumPost = async (postId: string, token: string, updatedAt: string): Promise<void> => {
  await api.delete(`/forum/posts/${postId}`, {
    headers: authHeaders(token), params: { post_updated_at: updatedAt },
  });
};

export type UploadImageResponse = {
  url: string;
  content_type: string;
};

export type RecognizeBoardResponse = {
  fen: string;
  confidence: number;
};

export const recognizeBoardImage = async (
  token: string,
  file: File,
  signal: AbortSignal,
): Promise<RecognizeBoardResponse> => {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<RecognizeBoardResponse>("/forum/recognize-board", form, {
    signal,
    headers: {
      ...authHeaders(token),
      "Content-Type": "multipart/form-data",
    },
    timeout: 60000,
  });
  return data;
};

export const uploadForumImage = async (
  token: string,
  file: File,
  signal: AbortSignal,
): Promise<UploadImageResponse> => {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<UploadImageResponse>("/forum/upload", form, {
    signal,
    headers: {
      ...authHeaders(token),
      "Content-Type": "multipart/form-data",
    },
  });
  return data;
};
