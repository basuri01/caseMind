import { Loader2 } from "lucide-react";

interface SpinnerProps {
  label?: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}

const SIZE_MAP = {
  sm: "h-4 w-4",
  md: "h-5 w-5",
  lg: "h-7 w-7",
};

export function Spinner({
  label = "Loading…",
  size = "md",
  className = "",
}: SpinnerProps) {
  return (
    <span
      role="status"
      className={`inline-flex items-center gap-2 text-sm text-[#A1A1AA] ${className}`}
    >
      <Loader2
        className={`${SIZE_MAP[size]} animate-spin text-[#E53946]`}
        aria-hidden="true"
      />
      <span>{label}</span>
    </span>
  );
}
