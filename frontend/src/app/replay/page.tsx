import type { Metadata } from "next";
import { Suspense } from "react";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { Skeleton } from "@/components/ui/skeleton";
import { ReplayWorkspace } from "@/features/replay/components/replay-workspace";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/replay");
export const metadata: Metadata = { title: "Historical Replay" };

export default function ReplayPage() {
  return (
    <PageContainer>
      <PageHeader title="Historical Replay" description={nav.description} />
      {/* Playback is driven by GET /api/v1/replay/... snapshots; no records are preloaded. */}
      {/* Reads ?stay=&t= (useSearchParams) → client-rendered inside this boundary. */}
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <ReplayWorkspace />
      </Suspense>
    </PageContainer>
  );
}
