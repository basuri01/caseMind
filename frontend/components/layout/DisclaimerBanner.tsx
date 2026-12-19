import { ShieldAlert } from "lucide-react";

interface DisclaimerBannerProps {
  className?: string;
}

export function DisclaimerBanner({ className = "" }: DisclaimerBannerProps) {
  return (
    <div
      role="note"
      aria-label="Investigative assistance disclaimer"
      className={`print-surface flex items-center gap-2.5 rounded-xl border border-[#24242C] bg-[#141419] px-3.5 py-2 text-xs text-[#A1A1AA] ${className}`}
    >
      <ShieldAlert
        className="h-4 w-4 shrink-0 text-[#F5B942]"
        aria-hidden="true"
      />
      <span>
        Investigative assistance only. Findings require officer verification.
      </span>
    </div>
  );
}
