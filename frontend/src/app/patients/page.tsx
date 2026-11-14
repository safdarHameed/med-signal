import { History, Hospital } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { ComingSoonPage } from "@/components/shared/coming-soon";
import { getNavItem } from "@/lib/navigation";

const nav = getNavItem("/patients");
export const metadata: Metadata = { title: nav.title };

const PLACES = [
  {
    href: "/replay",
    icon: History,
    title: "Replay: MIMIC-IV Demo stays",
    text: "Search a de-identified historical stay, then step through its observations, data quality and alerts as they were available at each time.",
  },
  {
    href: "/virtual-hospital",
    icon: Hospital,
    title: "Virtual Hospital: simulated beds",
    text: "Open a simulated bed to see its incoming synthetic FHIR observations, data quality and alerts.",
  },
] as const;

export default function PatientsPage() {
  return (
    <ComingSoonPage
      nav={nav}
      planned={["A cross-source patient directory and per-patient record view"]}
    >
      <section aria-labelledby="where-heading" className="flex w-full max-w-xl flex-col gap-3 text-left">
        <h2 id="where-heading" className="text-sm font-semibold text-foreground">
          Where patient observations are available today
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          {PLACES.map(({ href, icon: Icon, title, text }) => (
            <li key={href}>
              <Link
                href={href}
                className="flex h-full flex-col gap-1 rounded-md border bg-card px-3 py-2.5 hover:border-brand-teal/60 hover:bg-surface"
              >
                <span className="inline-flex items-center gap-1.5 text-sm font-medium">
                  <Icon className="size-4 text-brand-teal" aria-hidden /> {title}
                </span>
                <span className="text-xs text-muted-foreground">{text}</span>
              </Link>
            </li>
          ))}
        </ul>
        <p className="text-xs text-muted-foreground">
          The Overview lists the invented seed patients with their latest observations.
        </p>
      </section>
    </ComingSoonPage>
  );
}
