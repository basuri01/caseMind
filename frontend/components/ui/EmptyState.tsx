import type { ReactNode } from "react";
import { FolderOpen } from "lucide-react";

interface EmptyStateProps {
  title: string;
  description: string;
  icon?: ReactNode;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({
  title,
  description,
  icon,
  action,
  className = "",
}: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419] px-6 py-12 text-center ${className}`}
    >
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA]">
        {icon ?? <FolderOpen className="h-5 w-5" aria-hidden="true" />}
      </div>
      <h2 className="text-base font-semibold text-[#F4F4F6]">{title}</h2>
      <p className="mt-1 max-w-md text-sm text-[#A1A1AA]">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
