import { FlaskConical } from "lucide-react";
import type { Metadata } from "next";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { Badge } from "@/components/ui/badge";
import { OverviewDashboard } from "@/features/overview/components/overview-dashboard";
import { siteConfig } from "@/lib/site";

export const metadata: Metadata = { title: "Clinical Overview" };

export default function OverviewPage() {
  return (
    <PageContainer>
      <PageHeader
        title="Clinical Overview"
        description="Monitor patient status, clinical signals, and data reliability."
        badge={
          <Badge
            variant="outline"
            className="gap-1 border-brand-teal/30 bg-brand-teal-soft text-accent-foreground dark:bg-accent"
          >
            <FlaskConical className="size-3" aria-hidden />
            Demo environment
          </Badge>
        }
      />
      {/* All data comes from GET /api/v1/dashboard/overview (PostgreSQL via FastAPI). */}
      <OverviewDashboard />
      <p className="text-xs text-muted-foreground">
        Demonstration data is synthetic and illustrative. It does not describe real patients, is
        not derived from MIMIC-IV, and is not clinically validated. {siteConfig.name} does not
        diagnose patients or recommend treatment.
      </p>
    </PageContainer>
  );
}
