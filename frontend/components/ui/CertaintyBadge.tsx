import type { FindingCertainty } from "@/lib/api-types";
import { certaintyLabel } from "@/lib/format";

interface CertaintyBadgeProps {
  certainty?: FindingCertainty | null;
  confidence?: number;
  className?: string;
}

const CERTAINTY_CLASSES: Record<FindingCertainty, string> = {
  direct: "bg-[#1C1C23] text-[#F4F4F6] border-[#2E2E38]",
  paraphrase: "bg-[#1C1C23] text-[#A1A1AA] border-[#2E2E38]",
  inferred:
    "bg-[rgba(245,185,66,0.12)] text-[#F5B942] border-[rgba(245,185,66,0.28)]",
};

export function CertaintyBadge({
  certainty,
  confidence,
  className = "",
}: CertaintyBadgeProps) {
  if (!certainty && confidence === undefined) return null;

  const badgeStyle = certainty
    ? CERTAINTY_CLASSES[certainty]
    : "bg-[#1C1C23] text-[#A1A1AA] border-[#2E2E38]";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium tabular-nums ${badgeStyle} ${className}`}
    >
      <span>{certainty ? certaintyLabel(certainty) : "Certainty n/a"}</span>
      {confidence !== undefined && (
        <span className="text-[#71717A]">{Math.round(confidence * 100)}%</span>
      )}
    </span>
  );
}
