import { FlaskConical } from "lucide-react";

import { siteConfig } from "@/lib/site";

/** Persistent strip making the demonstration context unmistakable on every page. */
export function DemoEnvironmentBanner() {
  return (
    <div
      role="note"
      aria-label="Demonstration environment"
      className="flex items-center gap-2 border-b border-brand-teal/20 bg-brand-teal-soft/60 px-4 py-1.5 text-xs text-accent-foreground sm:px-6 dark:bg-accent/40"
    >
      <FlaskConical className="size-3.5 shrink-0" aria-hidden />
      <p className="min-w-0">
        <span className="font-medium">Demonstration environment.</span>{" "}
        <span className="text-accent-foreground/85">
          Research prototype, not for clinical use.
          <span className="hidden sm:inline">
            {" "}
            Data: de-identified MIMIC-IV Demo (historical, replay only), a simulated Virtual
            Hospital and invented seed records. No real-time hospital connection.
          </span>
        </span>
      </p>
      <span className="ml-auto hidden shrink-0 text-accent-foreground/70 md:inline">
        {siteConfig.name} v{siteConfig.version}
      </span>
    </div>
  );
}
