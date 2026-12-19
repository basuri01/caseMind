import { AlertOctagon, RefreshCw } from "lucide-react";

interface ErrorBoxProps {
  title?: string;
  message: string;
  code?: string;
  status?: number;
  onRetry?: () => void;
  className?: string;
}

export function ErrorBox({
  title = "Unable to complete request",
  message,
  code,
  status,
  onRetry,
  className = "",
}: ErrorBoxProps) {
  return (
    <div
      role="alert"
      className={`contradiction-wash rounded-xl border border-[rgba(229,57,70,0.38)] p-4 ${className}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <AlertOctagon
            className="mt-0.5 h-5 w-5 shrink-0 text-[#FF6B76]"
            aria-hidden="true"
          />
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-[#F4F4F6]">{title}</h2>
              {(status !== undefined || code) && (
                <span className="rounded-md border border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.16)] px-2 py-0.5 font-mono text-[11px] text-[#FF6B76]">
                  {status ? `${status}` : ""}
                  {status && code ? " · " : ""}
                  {code ?? ""}
                </span>
              )}
            </div>
            <p className="text-sm text-[#A1A1AA]">{message}</p>
          </div>
        </div>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Retry</span>
          </button>
        )}
      </div>
    </div>
  );
}
