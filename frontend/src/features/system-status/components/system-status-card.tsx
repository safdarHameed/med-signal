"use client";

import { Activity, Database, RefreshCw, Server } from "lucide-react";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { usePolling } from "@/hooks/use-polling";
import { env } from "@/lib/env";
import { getHealth, getReadiness } from "@/services/health";
import type { HealthResponse, ReadinessResponse } from "@/types/api";

const POLL_INTERVAL_MS = 15_000;

interface SystemStatus {
  health: HealthResponse;
  readiness: ReadinessResponse;
}

async function fetchSystemStatus(signal: AbortSignal): Promise<SystemStatus> {
  const [health, readiness] = await Promise.all([getHealth(signal), getReadiness(signal)]);
  return { health, readiness };
}

type Tone = "ok" | "warn" | "down" | "pending";

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-brand-teal-soft text-accent-foreground",
  warn: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  down: "bg-destructive/10 text-destructive",
  pending: "bg-muted text-muted-foreground",
};

function StatusRow({
  icon,
  label,
  value,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  tone: Tone;
}) {
  return (
    <div className="flex items-center justify-between gap-4 py-2">
      <div className="flex items-center gap-2 text-muted-foreground">
        {icon}
        <span>{label}</span>
      </div>
      <Badge className={TONE_CLASSES[tone]}>{value}</Badge>
    </div>
  );
}

export function SystemStatusCard() {
  const { status, data, error, refresh } = usePolling(fetchSystemStatus, POLL_INTERVAL_MS);

  const apiTone: Tone = status === "loading" ? "pending" : status === "error" ? "down" : "ok";
  const db = data?.readiness.checks.database;
  const dbTone: Tone =
    status === "loading" ? "pending" : status === "error" ? "down" : db?.status === "ok" ? "ok" : "warn";

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Activity className="size-4 text-brand-teal" aria-hidden />
          System status
        </CardTitle>
        <CardDescription>Live connectivity to the MedSignal API and database.</CardDescription>
        <CardAction>
          <Button variant="ghost" size="icon-sm" onClick={refresh} aria-label="Refresh status">
            <RefreshCw />
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="divide-y">
        <StatusRow
          icon={<Server className="size-4" aria-hidden />}
          label="API"
          tone={apiTone}
          value={
            status === "loading"
              ? "Checking…"
              : status === "error"
                ? "Unreachable"
                : `Online · v${data?.health.version}`
          }
        />
        <StatusRow
          icon={<Database className="size-4" aria-hidden />}
          label="Database"
          tone={dbTone}
          value={
            status === "loading"
              ? "Checking…"
              : status === "error"
                ? "Unknown"
                : db?.status === "ok"
                  ? `Connected${db.latency_ms != null ? ` · ${db.latency_ms} ms` : ""}`
                  : "Unavailable"
          }
        />
        {status === "error" && (
          <p className="pt-3 text-xs text-muted-foreground">
            {error.message} Expected at <code className="font-mono">{env.apiBaseUrl}</code>.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
