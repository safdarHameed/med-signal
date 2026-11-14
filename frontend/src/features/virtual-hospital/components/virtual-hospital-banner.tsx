import { Hospital } from "lucide-react";

/** Unmissable indicator that this screen shows simulated data from a local test server. */
export function VirtualHospitalBanner() {
  return (
    <div
      role="note"
      aria-label="Virtual hospital, simulated data"
      className="flex flex-col gap-1 rounded-lg border border-brand-teal/50 bg-brand-teal-soft px-4 py-2.5 text-foreground sm:flex-row sm:items-center sm:gap-3"
    >
      <span className="inline-flex shrink-0 items-center gap-2 text-xs font-semibold tracking-wide uppercase">
        <Hospital className="size-4 text-brand-teal" aria-hidden />
        Virtual hospital · Simulated data
      </span>
      <span className="text-xs text-foreground/80">
        Fictional patients published by a local HL7 FHIR R4 test server on this
        machine and polled by MedSignal. Not a real hospital, not real patients,
        not clinical monitoring.
      </span>
    </div>
  );
}
