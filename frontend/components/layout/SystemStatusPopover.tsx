"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, RefreshCw, X } from "lucide-react";
import type { Health, SystemStatus } from "@/lib/api-types";
import { ApiError, getSystemStatus, USE_FIXTURES } from "@/lib/api";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { Spinner } from "@/components/ui/Spinner";

interface SystemStatusPopoverProps {
  health: Health | null;
  healthError: boolean;
}

export function SystemStatusPopover({
  health,
  healthError,
}: SystemStatusPopoverProps) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getSystemStatus();
      setStatus(res);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setError({
          message:
            err instanceof Error
              ? err.message
              : "Could not load system status.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;

    function onPointerDown(e: PointerEvent) {
      if (!containerRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }

    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  function handleToggle() {
    const next = !open;
    setOpen(next);
    if (next) {
      loadStatus();
    }
  }

  return (
    <div ref={containerRef} className="relative flex items-center gap-2">
      {USE_FIXTURES && (
        <button
          type="button"
          onClick={handleToggle}
          aria-expanded={open}
          aria-haspopup="dialog"
          title="Serving example responses from docs/api/examples/ — click for system status"
          className="inline-flex items-center gap-1.5 rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] px-2.5 py-1 text-[11px] font-semibold tracking-wide text-[#F5B942] transition-colors hover:bg-[rgba(245,185,66,0.22)]"
        >
          <span
            className="h-1.5 w-1.5 rounded-full bg-[#F5B942]"
            aria-hidden="true"
          />
          <span>FIXTURES MODE</span>
        </button>
      )}

      {!USE_FIXTURES && (
        <button
          type="button"
          onClick={handleToggle}
          aria-expanded={open}
          aria-haspopup="dialog"
          title="View backend and Gemini status"
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors ${
            healthError
              ? "border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.14)] text-[#FF6B76] hover:bg-[rgba(229,57,70,0.22)]"
              : health?.ok
                ? "border-[rgba(34,197,94,0.30)] bg-[rgba(34,197,94,0.12)] text-[#4ADE80] hover:bg-[rgba(34,197,94,0.20)]"
                : "border-[#2E2E38] bg-[#1F1F27] text-[#A1A1AA] hover:bg-[#24242D]"
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              healthError
                ? "bg-[#E53946]"
                : health?.ok
                  ? "bg-[#22C55E]"
                  : "bg-[#71717A]"
            }`}
            aria-hidden="true"
          />
          <span>
            {healthError
              ? "API offline"
              : health?.ok
                ? health.mock_gemini
                  ? "Live API (Mock Gemini)"
                  : "Live API"
                : "Connecting…"}
          </span>
        </button>
      )}

      {open && (
        <div
          role="dialog"
          aria-label="System status"
          className="absolute right-0 top-full z-30 mt-2 w-80 rounded-2xl border border-[#24242C] bg-[#141419] p-4 shadow-2xl sm:w-96"
        >
          <div className="mb-3 flex items-center justify-between border-b border-[#22222A] pb-2.5">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[#E53946]" aria-hidden="true" />
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F4F4F6]">
                System Status
              </h2>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={loadStatus}
                disabled={loading}
                aria-label="Refresh system status"
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6] disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close system status"
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          {loading && !status ? (
            <div className="flex justify-center py-6">
              <Spinner size="sm" label="Checking system status…" />
            </div>
          ) : error ? (
            <ErrorBox
              title="System status unavailable"
              message={error.message}
              code={error.code}
              status={error.status}
              onRetry={loadStatus}
            />
          ) : status ? (
            <div className="space-y-3 text-xs">
              <dl className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#71717A]">Gemini mode</dt>
                  <dd className="font-mono text-[#F4F4F6]">
                    {status.mock_gemini ? "mock_gemini = true" : "live Gemini"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#71717A]">Standard model</dt>
                  <dd className="font-mono text-[#F4F4F6]">
                    {status.gemini_model ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#71717A]">Heavy model</dt>
                  <dd className="font-mono text-[#F4F4F6]">
                    {status.gemini_model_heavy ?? "—"}
                  </dd>
                </div>
                <div className="space-y-0.5">
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-[#71717A]">Orchestrator</dt>
                    <dd className="font-mono text-[#F4F4F6]">
                      {status.orchestrator}
                    </dd>
                  </div>
                  {status.orchestrator_detail && (
                    <p className="text-[11px] text-[#71717A]">
                      {status.orchestrator_detail}
                    </p>
                  )}
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#71717A]">Disk cache</dt>
                  <dd className="font-mono text-[#F4F4F6] tabular-nums">
                    {status.gemini_cache_enabled
                      ? `enabled (${status.gemini_cache_entries} entries)`
                      : "disabled"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[#71717A]">Quota day</dt>
                  <dd className="font-mono text-[#A1A1AA] tabular-nums">
                    {status.quota_day} · concurrency {status.gemini_concurrency}
                  </dd>
                </div>
              </dl>

              <div className="border-t border-[#22222A] pt-2.5">
                <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#A1A1AA]">
                  API Usage Today
                </p>
                {status.usage_today.length === 0 ? (
                  <p className="text-[#71717A]">No live API requests recorded today.</p>
                ) : (
                  <ul className="space-y-1.5">
                    {status.usage_today.map((u) => (
                      <li
                        key={u.model}
                        className="flex items-center justify-between rounded-lg border border-[#24242C] bg-[#0E0E12] px-2.5 py-1.5 font-mono text-[11px] tabular-nums"
                      >
                        <span className="truncate text-[#F4F4F6]">{u.model}</span>
                        <span className="text-[#A1A1AA]">
                          {u.requests} req · {u.rate_limited} 429 · {u.errors} err
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
