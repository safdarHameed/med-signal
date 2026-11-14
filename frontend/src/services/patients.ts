import { apiClient } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { IcuStay, Page, PatientDetail, PatientListItem } from "@/types/api";
import type { RiskLevel } from "@/types/clinical";

/** Typed client for /patients endpoints (no patient directory UI in this prototype). */
export interface ListPatientsParams {
  page?: number;
  page_size?: number;
  search?: string;
  risk_level?: readonly RiskLevel[];
  unit?: string;
}

export function listPatients(
  params: ListPatientsParams = {},
  signal?: AbortSignal,
): Promise<Page<PatientListItem>> {
  return apiClient.get<Page<PatientListItem>>(apiRoutes.patients(), {
    query: { ...params },
    signal,
    cache: "no-store",
  });
}

export function getPatient(patientId: string, signal?: AbortSignal): Promise<PatientDetail> {
  return apiClient.get<PatientDetail>(apiRoutes.patient(patientId), { signal, cache: "no-store" });
}

export function listPatientStays(patientId: string, signal?: AbortSignal): Promise<IcuStay[]> {
  return apiClient.get<IcuStay[]>(apiRoutes.patientStays(patientId), {
    signal,
    cache: "no-store",
  });
}
