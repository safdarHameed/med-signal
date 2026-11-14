import type { Metadata } from "next";
import { Suspense } from "react";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { Skeleton } from "@/components/ui/skeleton";
import { AssistantWorkspace } from "@/features/assistant/components/assistant-workspace";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/assistant");
export const metadata: Metadata = { title: nav.title };

export default function AssistantPage() {
  return (
    <PageContainer>
      <PageHeader title={nav.title} description={nav.description} />
      {/* Reads ?mode=&stay=&t=&alert=&episode= (useSearchParams) inside this boundary. */}
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <AssistantWorkspace />
      </Suspense>
    </PageContainer>
  );
}
