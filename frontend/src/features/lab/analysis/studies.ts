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

type StudyInput = { title: string; pgn: string; path: number[] };
const endpoint = "/engine/studies";
const headers = (token: string) => ({ Authorization: `Bearer ${token}` });

export async function getMyStudies(token: string, page: number, pageSize: number, q?: string) {
  const { data } = await api.get<{ items: Study[]; total: number }>(endpoint, {
    params: { page, page_size: pageSize, q: q?.trim() }, headers: headers(token),
  });
  return data;
}

export async function getMyStudy(token: string, id: string) {
  const { data } = await api.get<Study & StudyInput>(`${endpoint}/${encodeURIComponent(id)}`, { headers: headers(token) });
  return data;
}

export async function saveMyStudy(token: string, payload: StudyInput, id?: string) {
  const { data } = await api.request<Study>({
    url: id ? `${endpoint}/${encodeURIComponent(id)}` : endpoint,
    method: id ? "PUT" : "POST", data: payload, headers: headers(token),
  });
  return data;
}

export async function renameMyStudy(token: string, id: string, title: string) {
  const { data } = await api.patch<Study>(`${endpoint}/${encodeURIComponent(id)}`, { title }, { headers: headers(token) });
  return data;
}

export async function deleteMyStudy(token: string, id: string) {
  await api.delete(`${endpoint}/${encodeURIComponent(id)}`, { headers: headers(token) });
}

export function studyForumHref(study: Study) {
  return `/forum?compose=1&study=${encodeURIComponent(study.id)}`;
}
