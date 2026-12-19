import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  Loader2,
  XCircle,
} from "lucide-react";
import type {
  FileProcessingStatus,
  OfficerDecision,
  PipelineStatusCode,
  StageStatus,
  VerificationStatus,
} from "@/lib/api-types";
import {
  decisionLabel,
  pipelineStatusLabel,
  verificationStatusLabel,
} from "@/lib/format";

type AnyStatus =
  | VerificationStatus
  | PipelineStatusCode
  | OfficerDecision
  | FileProcessingStatus
  | StageStatus;

interface StatusBadgeProps {
  status: AnyStatus;
  kind?: "verification" | "pipeline" | "decision" | "processing";
  label?: string;
  className?: string;
}

type Tone = "verified" | "amber" | "failed" | "pending" | "running";

function resolveToneAndLabel(
  status: AnyStatus,
  kind?: StatusBadgeProps["kind"],
  overrideLabel?: string,
): { tone: Tone; text: string } {
  if (kind === "pipeline") {
    const s = status as PipelineStatusCode;
    const text = overrideLabel ?? pipelineStatusLabel(s);
    if (s === "done") return { tone: "verified", text };
    if (s === "done_with_errors") return { tone: "amber", text };
    if (s === "failed") return { tone: "failed", text };
    if (s === "running") return { tone: "running", text };
    return { tone: "pending", text };
  }

  if (kind === "decision") {
    const s = status as OfficerDecision;
    const text = overrideLabel ?? decisionLabel(s);
    if (s === "approved") return { tone: "verified", text };
    if (s === "rejected") return { tone: "failed", text };
    return { tone: "amber", text };
  }

  if (kind === "processing") {
    const s = status as FileProcessingStatus | StageStatus;
    if (s === "done") return { tone: "verified", text: overrideLabel ?? "Done" };
    if (s === "rate_limited") {
      return { tone: "amber", text: overrideLabel ?? "Rate limited" };
    }
    if (s === "failed") return { tone: "failed", text: overrideLabel ?? "Failed" };
    if (s === "processing" || s === "running") {
      return { tone: "running", text: overrideLabel ?? "Processing" };
    }
    if (s === "queued" || s === "pending") {
      return { tone: "pending", text: overrideLabel ?? "Queued" };
    }
    if (s === "skipped") {
      return { tone: "pending", text: overrideLabel ?? "Skipped" };
    }
    return { tone: "pending", text: overrideLabel ?? "Uploaded" };
  }

  // Default: verification_status
  const s = status as VerificationStatus;
  const text = overrideLabel ?? verificationStatusLabel(s);
  if (s === "verified") return { tone: "verified", text };
  if (s === "unverified") return { tone: "amber", text };
  if (s === "failed") return { tone: "failed", text };
  return { tone: "pending", text };
}

const TONE_CLASSES: Record<Tone, string> = {
  verified:
    "bg-[rgba(34,197,94,0.14)] text-[#4ADE80] border-[rgba(34,197,94,0.30)]",
  amber:
    "bg-[rgba(245,185,66,0.16)] text-[#F5B942] border-[rgba(245,185,66,0.35)]",
  failed:
    "bg-[rgba(229,57,70,0.16)] text-[#FF6B76] border-[rgba(229,57,70,0.35)]",
  running:
    "bg-[rgba(245,185,66,0.16)] text-[#F5B942] border-[rgba(245,185,66,0.35)]",
  pending: "bg-[#1F1F27] text-[#A1A1AA] border-[#2E2E38]",
};

function ToneIcon({ tone }: { tone: Tone }) {
  switch (tone) {
    case "verified":
      return <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    case "amber":
      return <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    case "failed":
      return <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    case "running":
      return (
        <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
      );
    case "pending":
      return <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
  }
}

export function StatusBadge({
  status,
  kind,
  label,
  className = "",
}: StatusBadgeProps) {
  const { tone, text } = resolveToneAndLabel(status, kind, label);
  const Icon =
    kind === "verification" && status === "unverified" ? (
      <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
    ) : (
      <ToneIcon tone={tone} />
    );

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONE_CLASSES[tone]} ${className}`}
    >
      {Icon}
      <span>{text}</span>
    </span>
  );
}
