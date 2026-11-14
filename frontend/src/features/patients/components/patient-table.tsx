"use client";

import { DatabaseZap, Search, SearchX } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatRelativeTime, formatVitalValue } from "@/lib/format";
import type { MonitoredPatientRow, VitalReading } from "@/types/dashboard";

import { ReliabilityBadge } from "./reliability-badge";

function NotRecorded() {
  return (
    <span className="text-muted-foreground" title="No observation available">
      —<span className="sr-only">Not recorded</span>
    </span>
  );
}

function Vital({ reading }: { reading: VitalReading | null }) {
  if (!reading) return <NotRecorded />;
  return (
    <span className="tabular whitespace-nowrap">
      <span className="font-medium text-foreground">{formatVitalValue(reading.value)}</span>
      <span className="ml-1 text-xs text-muted-foreground">{reading.unit}</span>
    </span>
  );
}

function BloodPressure({
  systolic,
  diastolic,
}: {
  systolic: VitalReading | null;
  diastolic: VitalReading | null;
}) {
  if (!systolic && !diastolic) return <NotRecorded />;
  const unit = systolic?.unit ?? diastolic?.unit ?? "";
  return (
    <span className="tabular whitespace-nowrap">
      <span className="font-medium text-foreground">
        {systolic ? formatVitalValue(systolic.value) : "—"}/
        {diastolic ? formatVitalValue(diastolic.value) : "—"}
      </span>
      <span className="ml-1 text-xs text-muted-foreground">{unit}</span>
    </span>
  );
}

export function PatientTable({
  patients,
  generatedAt,
}: {
  patients: readonly MonitoredPatientRow[];
  /** Server snapshot time used as the reference for "x min ago" labels. */
  generatedAt: string;
}) {
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);

  // Seeded demo records carry hand-assigned risk labels; they are deliberately not shown
  // or used for ordering (no clinical prediction model exists). Rows are ordered by label.
  const rows = useMemo(() => {
    const q = deferredQuery.trim().toLowerCase();
    return [...patients]
      .filter(
        (p) =>
          !q ||
          p.display_identifier.toLowerCase().includes(q) ||
          p.unit_name.toLowerCase().includes(q),
      )
      .sort((a, b) => a.display_identifier.localeCompare(b.display_identifier));
  }, [patients, deferredQuery]);

  if (patients.length === 0) {
    return (
      <EmptyState
        icon={DatabaseZap}
        title="No monitored patients"
        description="No demonstration records are currently available. Seed synthetic development data to populate this view."
        className="border-t"
      />
    );
  }

  return (
    <div className="flex flex-col">
      <div className="flex flex-col gap-3 border-b px-4 pb-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-xs">
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by patient ID or unit"
            aria-label="Search monitored patients by ID or unit"
            className="h-8 w-full rounded-md border bg-background pr-3 pl-8 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/30"
          />
        </div>
        <p className="text-xs text-muted-foreground">
          Seeded demonstration records (invented). No risk score is shown: no clinical
          prediction model exists.
        </p>
      </div>

      {rows.length === 0 ? (
        <EmptyState
          icon={SearchX}
          title="No matching patients"
          description="Try a different search term."
        >
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setQuery("");
            }}
          >
            Clear search
          </Button>
        </EmptyState>
      ) : (
        <Table>
          <TableHeader>
            <TableRow className="bg-surface/70 hover:bg-surface/70">
              <TableHead className="pl-4">Patient ID</TableHead>
              <TableHead className="text-right">Heart rate</TableHead>
              <TableHead className="text-right">SpO₂</TableHead>
              <TableHead className="text-right">Blood pressure</TableHead>
              <TableHead>Data reliability</TableHead>
              <TableHead className="pr-4">Last updated</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((p) => (
              <TableRow key={p.patient_id}>
                <TableCell className="pl-4">
                  <div className="flex flex-col">
                    <span className="tabular font-medium text-foreground">
                      {p.display_identifier}
                    </span>
                    <span className="text-xs text-muted-foreground">{p.unit_name}</span>
                  </div>
                </TableCell>
                <TableCell className="text-right">
                  <Vital reading={p.vitals.heart_rate} />
                </TableCell>
                <TableCell className="text-right">
                  <Vital reading={p.vitals.oxygen_saturation} />
                </TableCell>
                <TableCell className="text-right">
                  <BloodPressure
                    systolic={p.vitals.systolic_blood_pressure}
                    diastolic={p.vitals.diastolic_blood_pressure}
                  />
                </TableCell>
                <TableCell>
                  <ReliabilityBadge status={p.data_reliability} />
                </TableCell>
                <TableCell className="tabular pr-4 whitespace-nowrap text-muted-foreground">
                  {p.last_updated_at ? (
                    <time dateTime={p.last_updated_at} title={new Date(p.last_updated_at).toLocaleString()}>
                      {formatRelativeTime(p.last_updated_at, generatedAt)}
                    </time>
                  ) : (
                    "No observations"
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
