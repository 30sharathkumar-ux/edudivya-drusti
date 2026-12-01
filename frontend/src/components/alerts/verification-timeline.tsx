"use client";

import {
  AlertTriangle,
  ArrowRight,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Clock,
  MinusCircle,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/card";
import { dateTime, relativeTime } from "@/lib/format";
import type { Alert, VerificationStatus, VerificationTraceStep } from "@/lib/types";
import { cn } from "@/lib/utils";

const safeUrl = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : null);
const host = (u: string) => u.replace(/^https?:\/\/(www\.)?/, "").split("/")[0];

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  if (status === "verified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11.5px] font-medium text-emerald-800">
        <ShieldCheck className="size-3.5 text-emerald-700" /> Verified
      </span>
    );
  }
  if (status === "needs_review" || status === "unverified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11.5px] font-medium text-amber-800">
        <ShieldAlert className="size-3.5 text-amber-700" /> Needs review
      </span>
    );
  }
  if (status === "no_change") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-muted px-2.5 py-0.5 text-[11.5px] font-medium text-muted-foreground">
        <MinusCircle className="size-3.5" /> No change
      </span>
    );
  }
  if (status === "flagged") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2.5 py-0.5 text-[11.5px] font-medium text-danger">
        <ShieldAlert className="size-3.5" /> Unconfirmed
      </span>
    );
  }
  return null;
}

function StepIcon({ status }: { status: string }) {
  if (status === "verified" || status === "ok") return <CheckCircle2 className="size-4 text-emerald-700" />;
  if (status === "needs_review") return <ShieldAlert className="size-4 text-amber-700" />;
  if (status === "no_change") return <MinusCircle className="size-4 text-muted-foreground" />;
  if (status === "error") return <AlertTriangle className="size-4 text-danger" />;
  return <Clock className="size-4 text-muted-foreground" />;
}

const ACTION_LABELS: Record<string, string> = {
  evidence_collected: "Scout collected live evidence",
  scout_candidate_posted: "Scout posted to BAND room",
  lyzr_verdict: "Lyzr structured verdict",
  evidence_rule_enforced: "Safety evidence guard",
  confidence_check: "Confidence gate",
  verifier_decision_posted: "Verifier posted to BAND room",
  verification_error: "Verification fallback",
};

export function VerificationTimeline({
  alert,
  loading = false,
  error = null,
}: {
  alert: Alert;
  loading?: boolean;
  error?: string | null;
}) {
  if (loading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Verification</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Skeleton className="h-14 w-full rounded-xl" />
          <Skeleton className="h-14 w-full rounded-xl" />
        </CardContent>
      </Card>
    );
  }

  if (error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Verification</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-danger">{error}</p>
        </CardContent>
      </Card>
    );
  }

  const trace: VerificationTraceStep[] =
    (alert.verification_trace?.length
      ? alert.verification_trace
      : (alert.payload?.verification_trace as VerificationTraceStep[] | undefined)) ?? [];

  const lyzrStep = trace.find((s) => s.action === "lyzr_verdict");
  const guardStep = trace.find((s) => s.action === "evidence_rule_enforced");
  const bandRoomUrl = safeUrl(trace.find((s) => s.band_room_url)?.band_room_url);
  // Enforce invariant in UI too: if guard downgraded or evidence is absent on a verified claim, show needs_review.
  const lyzrEvidence = lyzrStep?.source_urls ?? [];
  const effectiveLyzrStatus =
    guardStep || (lyzrStep?.status === "verified" && lyzrEvidence.length === 0)
      ? "needs_review"
      : (lyzrStep?.status ?? alert.verification_status);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="size-4 text-primary" /> Lyzr Structured Verdict
            </CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              BAND coordinates the agents; Lyzr independently verifies the evidence.
            </p>
          </div>
          <VerificationBadge status={effectiveLyzrStatus} />
        </CardHeader>
        <CardContent className="space-y-3">
          {lyzrStep ? (
            <div className="rounded-xl border border-border bg-muted/30 p-3.5 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span>
                  Decision: <strong className="text-foreground">{effectiveLyzrStatus}</strong>
                  {typeof lyzrStep.confidence === "number" && ` · ${Math.round(lyzrStep.confidence * 100)}% confidence`}
                </span>
                <span className="tabular-nums">
                  {typeof lyzrStep.latency_ms === "number" ? `${lyzrStep.latency_ms} ms · ` : ""}
                  <time dateTime={lyzrStep.timestamp} title={dateTime(lyzrStep.timestamp)}>
                    {relativeTime(lyzrStep.timestamp)}
                  </time>
                </span>
              </div>
              <p className="mt-2 text-[13.5px] leading-relaxed text-foreground/90">{lyzrStep.summary}</p>
              {lyzrStep.source_urls.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-2">
                  {lyzrStep.source_urls.map((u) => {
                    const clean = safeUrl(u);
                    if (!clean) return null;
                    return (
                      <a
                        key={clean}
                        href={clean}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex max-w-full items-center gap-1 rounded-full border border-border bg-surface px-2.5 py-1 text-xs text-muted-foreground hover:text-foreground"
                      >
                        <span className="truncate">{host(clean)}</span>
                        <ArrowUpRight className="size-3 shrink-0" />
                      </a>
                    );
                  })}
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-border p-3.5 text-xs text-muted-foreground">
              <p className="font-medium text-foreground">
                Status: {alert.verification_status === "not_applicable" ? "Direct provider alert" : alert.verification_status}
              </p>
              <p className="mt-1">
                {alert.verification_status === "not_applicable"
                  ? "This alert came directly from provider evidence before BAND/Lyzr agent tracing ran."
                  : alert.explanation || "Verification status came from the provider rule check."}
              </p>
            </div>
          )}

          <div className="rounded-lg border border-amber-200/70 bg-amber-50/50 px-3 py-2 text-xs text-amber-950">
            <strong>Safety rule:</strong> A <code className="font-mono">verified</code> verdict without source evidence is downgraded to{" "}
            <code className="font-mono">needs_review</code>.
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <CardTitle className="flex items-center gap-2 text-base">
            <Bot className="size-4 text-primary" /> Verification Timeline
          </CardTitle>
          {bandRoomUrl && (
            <a
              href={bandRoomUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              Open BAND room <ArrowUpRight className="size-3.5" />
            </a>
          )}
        </CardHeader>
        <CardContent>
          {trace.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No multi-agent BAND trace was recorded for this alert. Threshold checks with BAND and Lyzr enabled record every Scout → Verifier → Lyzr step here.
            </p>
          ) : (
            <ol className="space-y-3">
              {trace.map((step, idx) => (
                <li key={`${step.action}-${idx}`} className="relative flex gap-3 rounded-xl border border-border/80 bg-surface p-3">
                  <div className="mt-0.5 shrink-0">
                    <StepIcon status={step.status} />
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                        <span className="text-[13px] font-semibold text-foreground">{step.agent}</span>
                        {step.handle && (
                          <span className="truncate rounded-full bg-muted px-2 py-0.5 font-mono text-[11px] text-muted-foreground">
                            @{step.handle}
                          </span>
                        )}
                      </div>
                      <span className="text-[11.5px] text-subtle tabular-nums">
                        {typeof step.latency_ms === "number" ? `${step.latency_ms} ms · ` : ""}
                        <time dateTime={step.timestamp} title={dateTime(step.timestamp)}>
                          {relativeTime(step.timestamp)}
                        </time>
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-medium text-muted-foreground">
                        {ACTION_LABELS[step.action] ?? step.action}
                      </span>
                      <span
                        className={cn(
                          "rounded-full px-2 py-0.5 text-[11px] font-medium",
                          step.status === "verified" || step.status === "ok"
                            ? "bg-emerald-50 text-emerald-800"
                            : step.status === "needs_review"
                              ? "bg-amber-50 text-amber-800"
                              : step.status === "error"
                                ? "bg-red-50 text-danger"
                                : "bg-muted text-muted-foreground",
                        )}
                      >
                        {step.status}
                      </span>
                      <span className="text-[11px] text-subtle">Decision: {step.decision}</span>
                    </div>
                    <p className="break-words text-[13px] leading-relaxed text-foreground/85">{step.summary}</p>
                    {step.source_urls?.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {step.source_urls.map((u) => {
                          const clean = safeUrl(u);
                          if (!clean) return null;
                          return (
                            <a
                              key={clean}
                              href={clean}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex max-w-full items-center gap-1 text-[11.5px] text-primary underline-offset-2 hover:underline"
                            >
                              <span className="truncate">{host(clean)}</span>
                              <ArrowUpRight className="size-3 shrink-0" />
                            </a>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function VerificationPipelinePanel({
  watchType,
  bandStatus,
  lyzrStatus,
  loading = false,
  error = null,
}: {
  watchType: string;
  bandStatus?: string;
  lyzrStatus?: string;
  loading?: boolean;
  error?: string | null;
}) {
  const isThreshold = watchType === "flight" || watchType === "stock" || watchType === "topic";

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
        <CardTitle className="text-base">Verification Pipeline</CardTitle>
        <span className="rounded-full bg-muted px-2.5 py-0.5 text-[11.5px] font-medium text-foreground">
          Scout <ArrowRight className="inline size-3" /> Verifier <ArrowRight className="inline size-3" /> Lyzr
        </span>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {loading ? (
          <Skeleton className="h-16 w-full rounded-xl" />
        ) : error ? (
          <p className="text-xs text-danger">{error}</p>
        ) : (
          <>
            <p className="text-[13px] leading-relaxed text-muted-foreground">
              {isThreshold
                ? "When this threshold crosses, Scout posts raw evidence to BAND, Verifier asks Lyzr for structured JSON verification, and only evidence-backed alerts reach your family."
                : "Official job & topic notices link directly to verified source domains and include You.com research checks."}
            </p>
            <div className="grid gap-2 sm:grid-cols-3">
              {[
                ["BAND Scout", bandStatus === "configured" ? "Ready" : "Optional / off", "@30sharathkumar/divya-drishti"],
                ["BAND Verifier", bandStatus === "configured" ? "Ready" : "Optional / off", "@30sharathkumar/divya-drusti-verifier"],
                ["Lyzr Agent", lyzrStatus === "configured" ? "Ready" : "Disabled", "Structured JSON check"],
              ].map(([label, state, sub]) => (
                <div key={label} className="rounded-xl border border-border/80 bg-muted/25 p-2.5">
                  <p className="text-xs font-medium text-foreground">{label}</p>
                  <p className="mt-0.5 text-[11.5px] font-semibold text-primary">{state}</p>
                  <p className="mt-0.5 truncate font-mono text-[10.5px] text-muted-foreground">{sub}</p>
                </div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              Safety rule: A <code className="font-mono">verified</code> verdict without source evidence is downgraded to{" "}
              <code className="font-mono">needs_review</code>.
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
