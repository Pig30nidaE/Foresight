"use client";

import { useMyProfile } from "./useMyProfile";

export function useQuill() {
  return useMyProfile().data?.customization.quill ?? "swan";
}
