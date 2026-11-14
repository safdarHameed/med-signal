import { apiClient, invalidResponse } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { Page } from "@/types/api";
import type { SourceDataset } from "@/types/clinical";
import type { ReplayMetadata, ReplaySnapshot, ReplayStaySummary } from "@/types/replay";

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

export interface ListReplayStaysParams {
  page?: number;
  page_size?: number;
  source_dataset?: SourceDataset;
  search?: string;
}

export function listReplayStays(
  params: ListReplayStaysParams = {},
  signal?: AbortSignal,
): Promise<Page<ReplayStaySummary>> {
  return apiClient.get<Page<ReplayStaySummary>>(apiRoutes.replayStays(), {
    query: { ...params },
    signal,
    cache: "no-store",
  });
}

export function getReplayMetadata(stayId: string, signal?: AbortSignal): Promise<ReplayMetadata> {
  return apiClient.get<ReplayMetadata>(apiRoutes.replayStay(stayId), { signal, cache: "no-store" });
}

/** Snapshot at elapsed time t; `since` (previous t) returns newly available observations. */
export async function getReplaySnapshot(
  stayId: string,
  t: number,
  since: number | null,
  signal?: AbortSignal,
): Promise<ReplaySnapshot> {
  const data = await apiClient.get<unknown>(apiRoutes.replaySnapshot(stayId), {
    query: { t: Math.round(t), since: since === null ? undefined : Math.round(since) },
    signal,
    cache: "no-store",
  });
  if (
    !isRecord(data) ||
    typeof data.elapsed_seconds !== "number" ||
    !Array.isArray(data.latest) ||
    !isRecord(data.treatments) ||
    !Array.isArray(data.new_observations)
  ) {
    throw invalidResponse("replay snapshot");
  }
  return data as unknown as ReplaySnapshot;
}
