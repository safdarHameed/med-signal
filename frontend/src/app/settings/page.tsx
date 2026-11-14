import type { Metadata } from "next";

import { ComingSoonPage } from "@/components/shared/coming-soon";
import { SystemStatusCard } from "@/features/system-status/components/system-status-card";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/settings");
export const metadata: Metadata = { title: nav.title };

export default function SettingsPage() {
  return (
    <ComingSoonPage
      nav={nav}
      planned={[
        "Monitoring preferences and alert thresholds display",
        "Notification preferences",
        "User and team management (after authentication is added)",
      ]}
    >
      <section aria-labelledby="system-heading" className="flex max-w-md flex-col gap-3">
        <h2 id="system-heading" className="text-sm font-semibold text-foreground">
          System
        </h2>
        <SystemStatusCard />
      </section>
    </ComingSoonPage>
  );
}
