import type { Metadata } from "next";
import { Suspense } from "react";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { Skeleton } from "@/components/ui/skeleton";
import { AnalyticsWorkspace } from "@/features/analytics/components/analytics-workspace";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/analytics");
export const metadata: Metadata = { title: nav.title };

export default function AnalyticsPage() {
  return (
    <PageContainer>
      <PageHeader title={nav.title} description={nav.description} />
      {/* Reads ?source=&window= (useSearchParams) inside this boundary. */}
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <AnalyticsWorkspace />
      </Suspense>
    </PageContainer>
  );
}
