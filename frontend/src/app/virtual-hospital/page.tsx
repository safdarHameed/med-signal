import type { Metadata } from "next";
import { Suspense } from "react";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { Skeleton } from "@/components/ui/skeleton";
import { VirtualWard } from "@/features/virtual-hospital/components/virtual-ward";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/virtual-hospital");
export const metadata: Metadata = { title: "Virtual Hospital" };

export default function VirtualHospitalPage() {
  return (
    <PageContainer>
      <PageHeader title="Virtual Hospital" description={nav.description} />
      {/* Polls GET /api/v1/virtual-hospital/...; simulated FHIR data only. */}
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <VirtualWard />
      </Suspense>
    </PageContainer>
  );
}
