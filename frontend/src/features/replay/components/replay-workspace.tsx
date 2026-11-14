"use client";

import { History } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { EmptyState } from "@/components/shared/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { ReplayStaySummary } from "@/types/replay";

import { ReplayBanner } from "./replay-banner";
import { ReplaySession } from "./replay-session";
import { StayPicker } from "./stay-picker";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Selected stay lives in the URL (?stay=<id>&t=<elapsed seconds>) so positions can be shared. */
export function ReplayWorkspace() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const rawStay = params.get("stay");
  const stayId = rawStay && UUID.test(rawStay) ? rawStay : null;
  const initialT = Number.parseInt(params.get("t") ?? "0", 10);

  const select = (s: ReplayStaySummary) => {
    router.replace(`${pathname}?stay=${encodeURIComponent(s.stay_id)}`, { scroll: false });
  };

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
      <Card className="lg:sticky lg:top-20">
        <CardHeader>
          <CardTitle>ICU stays</CardTitle>
        </CardHeader>
        <CardContent>
          <StayPicker selectedId={stayId} onSelect={select} />
        </CardContent>
      </Card>
      <div className="min-w-0">
        {stayId ? (
          <ReplaySession
            key={stayId}
            stayId={stayId}
            initialElapsed={Number.isFinite(initialT) ? initialT : 0}
          />
        ) : (
          <div className="flex flex-col gap-4">
            <ReplayBanner />
            <Card>
              <CardContent>
                <EmptyState
                  icon={History}
                  title="Select a completed ICU stay"
                  description="Choose a stay to replay how its observations and infusions became available, from ICU admission to discharge."
                />
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </div>
  );
}
