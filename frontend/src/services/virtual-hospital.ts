import { apiClient, invalidResponse } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type {
  FeedStatus,
  LiveSnapshot,
  VirtualStay,
} from "@/types/virtual-hospital";

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

export function getVirtualHospitalFeed(
  signal?: AbortSignal,
): Promise<FeedStatus> {
  return apiClient.get<FeedStatus>(apiRoutes.virtualHospitalFeed(), {
    signal,
    cache: "no-store",
  });
}

export async function listVirtualStays(
  signal?: AbortSignal,
): Promise<VirtualStay[]> {
  const data = await apiClient.get<unknown>(apiRoutes.virtualHospitalStays(), {
    signal,
    cache: "no-store",
  });
  if (!Array.isArray(data)) throw invalidResponse("virtual hospital stays");
  return data as VirtualStay[];
}

/** What MedSignal has received for a simulated stay as of now; `since` = previous elapsed. */
export async function getLiveSnapshot(
  stayId: string,
  since: number | null,
  signal?: AbortSignal,
): Promise<LiveSnapshot> {
  const data = await apiClient.get<unknown>(
    apiRoutes.virtualHospitalLive(stayId),
    {
      query: { since: since === null ? undefined : Math.round(since) },
      signal,
      cache: "no-store",
    },
  );
  if (
    !isRecord(data) ||
    typeof data.elapsed_seconds !== "number" ||
    typeof data.as_of !== "string" ||
    !Array.isArray(data.latest) ||
    !isRecord(data.data_quality)
  ) {
    throw invalidResponse("live snapshot");
  }
  return data as unknown as LiveSnapshot;
}
