import { Eye, GitBranch } from "lucide-react";
import type { FindingKind } from "@/lib/api-types";
import { kindLabel } from "@/lib/format";

interface KindBadgeProps {
  kind: FindingKind;
  className?: string;
}

export function KindBadge({ kind, className = "" }: KindBadgeProps) {
  const isInference = kind === "inference";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
        isInference
          ? "border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.10)] text-[#F5B942]"
          : "border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA]"
      } ${className}`}
    >
      {isInference ? (
        <GitBranch className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      ) : (
        <Eye className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      )}
      <span>{kindLabel(kind)}</span>
    </span>
  );
}
