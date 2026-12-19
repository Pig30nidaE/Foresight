import api from "@/shared/lib/api";

export type Study = {
  id: string;
  title: string;
  fen: string;
  ply: number;
  opening: string | null;
  variation_count: number;
  annotation_count: number;
  created_at: string;
  updated_at: string;
};

export type StudyRevision = Pick<Study, "id" | "updated_at">;
type StudyInput = { title: string; pgn: string; path: number[] };
const endpoint = "/engine/studies";
const headers = (token: string) => ({ Authorization: `Bearer ${token}` });

export async function getMyStudies(token: string, page: number, pageSize: number, q?: string, signal?: AbortSignal) {
  const { data } = await api.get<{ items: Study[]; total: number }>(endpoint, {
    params: { page, page_size: pageSize, q: q?.trim() }, headers: headers(token), signal,
  });
  return data;
}

export async function getMyStudy(token: string, id: string, signal: AbortSignal) {
  const { data } = await api.get<Study & StudyInput>(`${endpoint}/${encodeURIComponent(id)}`, { headers: headers(token), signal });
  return data;
}

export async function saveMyStudy(token: string, payload: StudyInput, study?: StudyRevision) {
  const { data } = await api.request<Study>({
    url: study ? `${endpoint}/${encodeURIComponent(study.id)}` : endpoint,
    method: study ? "PUT" : "POST", data: payload, headers: headers(token),
    params: { updated_at: study?.updated_at },
  });
  return data;
}

export async function renameMyStudy(token: string, { id, updated_at }: StudyRevision, title: string) {
  const { data } = await api.patch<Study>(`${endpoint}/${encodeURIComponent(id)}`, { title }, {
    headers: headers(token), params: { updated_at },
  });
  return data;
}

export async function deleteMyStudy(token: string, { id, updated_at }: StudyRevision) {
  await api.delete(`${endpoint}/${encodeURIComponent(id)}`, { headers: headers(token), params: { updated_at } });
}

export function studyForumHref(study: Study) {
  return `/forum?compose=1&study=${encodeURIComponent(study.id)}`;
}
