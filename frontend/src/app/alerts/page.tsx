import type { Metadata } from "next";
import { Suspense } from "react";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { Skeleton } from "@/components/ui/skeleton";
import { AlertsWorkspace } from "@/features/alerts/components/alerts-workspace";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/alerts");
export const metadata: Metadata = { title: nav.title };

export default function AlertsPage() {
  return (
    <PageContainer>
      <PageHeader title="Alerts" description={nav.description} />
      {/* Reads ?alert= (useSearchParams) → client-rendered inside this boundary. */}
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <AlertsWorkspace />
      </Suspense>
    </PageContainer>
  );
}
