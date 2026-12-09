/**
 * 오프닝 티어 API
 * ─────────────────────────────────────────
 * Endpoint: GET /api/v1/opening-tier/*
 * 로그인 필요. backend bridge JWT를 Authorization 헤더로 전달합니다.
 */
import api from "@/shared/lib/api";
import { getBackendJwt } from "@/shared/lib/backendJwt";
import type { OpeningTierResponse, BracketsResponse, OpeningDetail } from "./types";

/** 웹 클라이언트 식별 헤더. 인증은 Authorization bearer token으로 처리합니다. */
const OPENING_TIER_HEADERS = {
  "X-Foresight-Client": "web-ui",
} as const;

export const getOpeningTiers = async (
  rating: number,
  speed: string,
  color: string,
  q?: string
): Promise<OpeningTierResponse> => {
  const token = await getBackendJwt();
  const { data } = await api.get("/opening-tier/global", {
    params: { rating, speed, color, q: q?.trim() || undefined },
    headers: { ...OPENING_TIER_HEADERS, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    timeout: 300_000,
  });
  return data as OpeningTierResponse;
};

export const getRatingBrackets = async (speed: string): Promise<BracketsResponse> => {
  const token = await getBackendJwt();
  const { data } = await api.get("/opening-tier/brackets", {
    params: { speed },
    headers: { ...OPENING_TIER_HEADERS, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  return data as BracketsResponse;
};

export const getOpeningDetail = async (
  eco: string,
  name: string,
  color: string = "white"
): Promise<OpeningDetail> => {
  const token = await getBackendJwt();
  const { data } = await api.get("/opening-tier/detail", {
    params: { eco, name, color },
    headers: { ...OPENING_TIER_HEADERS, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    timeout: 30_000,
  });
  return data as OpeningDetail;
};

export { api };
