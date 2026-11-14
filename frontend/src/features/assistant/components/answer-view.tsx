"use client";

import {
  ArrowUpRight,
  Ban,
  CircleAlert,
  Database,
  Hospital,
  Lock,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { Fragment, useState } from "react";

import { cn } from "@/lib/utils";
import type { AssistantAnswer, EvidenceItem } from "@/types/assistant";

import {
  KIND_LABEL,
  POINT_META,
  REASON_TITLE,
  STATUS_META,
  evidenceHref,
} from "../meta";

const REF_GROUP = /\[([A-Z]\d*(?:\s*,\s*[A-Z]\d*)*)\]/g;

function RefChip({ refId, onSelect }: { refId: string; onSelect: (ref: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onSelect(refId)}
      className="mx-0.5 inline-flex items-center rounded border border-brand-teal/50 bg-brand-teal/10 px-1 font-mono text-[10px] leading-4 font-semibold text-foreground align-[1px] hover:bg-brand-teal/25 focus-visible:ring-2 focus-visible:ring-brand-teal/60 focus-visible:outline-none"
      aria-label={`Show evidence ${refId}`}
    >
      {refId}
    </button>
  );
}

/** Text with [O1, A2] references rendered as evidence chips. */
function Cited({ text, onSelect }: { text: string; onSelect: (ref: string) => void }) {
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(REF_GROUP)) {
    parts.push(text.slice(last, m.index));
    m[1].split(",").forEach((r) =>
      parts.push(<RefChip key={`${m.index}-${r}`} refId={r.trim()} onSelect={onSelect} />),
    );
    last = (m.index ?? 0) + m[0].length;
  }
  parts.push(text.slice(last));
  return (
    <>
      {parts.map((p, i) => (
        <Fragment key={i}>{p}</Fragment>
      ))}
    </>
  );
}

function EvidenceRow({
  item,
  highlighted,
}: {
  item: EvidenceItem;
  highlighted: boolean;
}) {
  const href = evidenceHref(item);
  return (
    <li
      id={`evidence-${item.ref}`}
      className={cn(
        "flex scroll-mt-24 flex-col gap-0.5 rounded-md border bg-background px-3 py-2 transition-shadow",
        highlighted && "ring-2 ring-brand-teal/70",
      )}
    >
      <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-muted-foreground">
        <span className="rounded bg-brand-navy px-1 font-mono text-[10px] font-semibold text-white dark:bg-primary dark:text-primary-foreground">
          {item.ref}
        </span>
        <span>{KIND_LABEL[item.kind]}</span>
        {item.time_label && <span className="tabular">{item.time_label}</span>}
        {href && (
          <Link
            href={href}
            className="ml-auto inline-flex items-center gap-0.5 font-medium text-brand-teal hover:underline"
          >
            Open <ArrowUpRight className="size-3" aria-hidden />
          </Link>
        )}
      </span>
      <span className="text-sm font-medium">{item.title}</span>
      <span className="text-xs break-words text-foreground/80">{item.detail}</span>
    </li>
  );
}

/** One assistant turn: answer, labelled points, evidence, time and privacy context. */
export function AnswerView({ answer }: { answer: AssistantAnswer }) {
  const [highlight, setHighlight] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(answer.status !== "ANSWERED");
  const cited = answer.evidence.filter((e) => e.cited);
  const others = answer.evidence.filter((e) => !e.cited);
  const status = STATUS_META[answer.status];

  const select = (ref: string) => {
    setHighlight(ref);
    if (!cited.some((e) => e.ref === ref)) setShowAll(true);
    requestAnimationFrame(() =>
      document
        .getElementById(`evidence-${ref}`)
        ?.scrollIntoView({ behavior: "smooth", block: "nearest" }),
    );
  };

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-medium",
            status.className,
          )}
        >
          {answer.status === "ANSWERED" ? (
            <Sparkles className="size-3 text-brand-teal" aria-hidden />
          ) : answer.status === "DECLINED" ? (
            <Ban className="size-3" aria-hidden />
          ) : (
            <CircleAlert className="size-3 text-status-warning" aria-hidden />
          )}
          {status.label}
        </span>
        {answer.privacy.simulated && (
          <span className="inline-flex items-center gap-1 rounded-full border border-brand-teal/40 px-2 py-0.5 font-semibold">
            <Hospital className="size-3" aria-hidden /> SIMULATED DATA
          </span>
        )}
        <span className="text-muted-foreground">{answer.time_context.description}</span>
      </div>

      {answer.message && (
        <div
          className={cn(
            "flex items-start gap-2 rounded-md border px-3 py-2 text-sm",
            answer.status === "DECLINED"
              ? "bg-surface"
              : "border-status-warning/40 bg-status-warning-soft",
          )}
          role="note"
        >
          {answer.unavailable_reason === "PRIVACY_POLICY" ? (
            <Lock className="mt-0.5 size-4 shrink-0" aria-hidden />
          ) : (
            <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          )}
          <span>
            {answer.unavailable_reason && (
              <span className="font-semibold">{REASON_TITLE[answer.unavailable_reason]}. </span>
            )}
            {answer.message}
          </span>
        </div>
      )}

      {answer.key_facts.length > 0 && (
        <section
          className="flex flex-col gap-1.5 rounded-md border border-l-4 border-l-brand-navy bg-surface/60 px-3 py-2 dark:border-l-primary"
          aria-label="From MedSignal records"
        >
          <h4 className="flex items-center gap-1.5 text-xs font-semibold">
            <Database className="size-3.5" aria-hidden /> From MedSignal records
            <span className="font-normal text-muted-foreground">
              · stated by MedSignal, not AI-generated
            </span>
          </h4>
          <ul className="flex flex-col gap-1 text-sm">
            {answer.key_facts.map((f, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-2 size-1 shrink-0 rounded-full bg-brand-navy dark:bg-primary" aria-hidden />
                <span className="min-w-0">
                  <Cited text={f.text} onSelect={select} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(answer.answer || answer.points.length > 0) && (
        <h4 className="flex items-center gap-1.5 text-xs font-semibold">
          <Sparkles className="size-3.5 text-brand-teal" aria-hidden /> AI explanation
          <span className="font-normal text-muted-foreground">
            · generated, then checked against the evidence; may contain errors
          </span>
        </h4>
      )}

      {answer.answer && (
        <p className="text-sm leading-relaxed">
          <Cited text={answer.answer} onSelect={select} />
        </p>
      )}

      {answer.points.length > 0 && (
        <ul className="flex flex-col gap-1.5" aria-label="AI explanation details">
          {answer.points.map((p, i) => (
            <li key={i} className="flex items-start gap-2 text-sm">
              <span
                className={cn(
                  "mt-0.5 shrink-0 rounded border px-1.5 py-px text-[10px] font-semibold tracking-wide uppercase",
                  POINT_META[p.kind].className,
                )}
              >
                {POINT_META[p.kind].label}
              </span>
              <span className={cn("min-w-0", p.kind === "UNSUPPORTED" && "text-muted-foreground")}>
                <Cited text={p.text} onSelect={select} />
                {p.refs
                  .filter((r) => !p.text.includes(r))
                  .map((r) => (
                    <RefChip key={r} refId={r} onSelect={select} />
                  ))}
                {p.note && (
                  <span className="block text-[11px] text-status-critical-foreground">{p.note}</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}

      {answer.missing_information.length > 0 && (
        <div className="text-sm">
          <p className="text-xs font-semibold text-muted-foreground">
            Missing or overdue (computed by MedSignal)
          </p>
          <ul className="ml-4 list-disc text-sm">
            {answer.missing_information.map((m, i) => (
              <li key={i}>
                <Cited text={m} onSelect={select} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {answer.safety_notes.map((n, i) => (
        <p
          key={i}
          className="rounded-md border border-brand-navy/30 bg-brand-navy/5 px-3 py-2 text-xs dark:border-primary/40"
        >
          {n}
        </p>
      ))}

      {answer.evidence.length > 0 && (
        <section className="flex flex-col gap-1.5" aria-label="Supporting evidence">
          {cited.length > 0 && (
            <>
              <h4 className="text-xs font-semibold text-muted-foreground">
                Supporting evidence ({cited.length})
              </h4>
              <ul className="flex flex-col gap-1.5">
                {cited.map((e) => (
                  <EvidenceRow key={e.ref} item={e} highlighted={highlight === e.ref} />
                ))}
              </ul>
            </>
          )}
          {others.length > 0 && (
            <details
              open={showAll}
              onToggle={(e) => setShowAll((e.target as HTMLDetailsElement).open)}
            >
              <summary className="cursor-pointer text-xs font-semibold text-brand-teal">
                {cited.length > 0 ? "Other retrieved evidence" : "Retrieved MedSignal evidence"} (
                {others.length})
              </summary>
              <ul className="mt-1.5 flex max-h-[28rem] flex-col gap-1.5 overflow-y-auto pr-1">
                {others.map((e) => (
                  <EvidenceRow key={e.ref} item={e} highlighted={highlight === e.ref} />
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      <footer className="flex flex-col gap-1 border-t pt-2 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1">
          <Lock className="size-3" aria-hidden />
          {answer.privacy.sent_to_provider
            ? `Context was sent to the configured ${answer.privacy.provider_locality ?? ""} AI provider (no identifiers).`
            : "No data left MedSignal for this answer."}
        </span>
        {answer.validation.notes.map((n, i) => (
          <span key={i}>{n}</span>
        ))}
        <span>{answer.disclaimer}</span>
      </footer>
    </div>
  );
}
