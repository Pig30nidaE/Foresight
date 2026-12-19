import { queryOptions } from "@tanstack/react-query";
import type { Platform } from "@/shared/types";
import { getMyAnalysisReport } from "./api";
import { profileToken } from "./controls";

// The report and its practice positions are two views of the same response.
export function analysisReportOptions(scope: string | null, platform?: Platform) {
  return queryOptions({
    queryKey: ["analysis-report", scope, platform],
    queryFn: async ({ signal }) => getMyAnalysisReport(await profileToken(), platform, signal),
    gcTime: 60_000,
  });
}
