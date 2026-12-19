"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { History, RefreshCw, X } from "lucide-react";
import type { AuditOut } from "@/lib/api-types";
import { ApiError, getCaseAudit } from "@/lib/api";
import { formatIsoTimestamp, shortenId } from "@/lib/format";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { Spinner } from "@/components/ui/Spinner";

interface AuditLogDrawerProps {
  open: boolean;
  caseId: string;
  timezone: string;
  refreshKey: number;
  suppressEscape?: boolean;
  onClose: () => void;
}

type AuditFilter = "all" | "decision" | "pipeline" | "file" | "view";

function matchesFilter(entry: AuditOut, filter: AuditFilter): boolean {
  if (filter === "all") return true;
  if (filter === "decision") return entry.action === "decision";
  if (filter === "pipeline") return entry.action.startsWith("pipeline");
  if (filter === "file") {
    return (
      entry.target_type === "file" ||
      entry.action === "upload" ||
      entry.action === "clock_offset" ||
      entry.action === "verify_integrity"
    );
  }
  return entry.action === "view";
}

function formatDetailValue(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "string" || typeof val === "number" || typeof val === "boolean") {
    return String(val);
  }
  try {
    return JSON.stringify(val);
  } catch {
    return String(val);
  }
}

export function AuditLogDrawer({
  open,
  caseId,
  timezone,
  refreshKey,
  suppressEscape = false,
  onClose,
}: AuditLogDrawerProps) {
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const [entries, setEntries] = useState<AuditOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);
  const [filter, setFilter] = useState<AuditFilter>("all");

  const loadAudit = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await getCaseAudit(caseId, 500);
      setEntries(res);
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
            err instanceof Error ? err.message : "Could not load audit log.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    if (!open) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();
    return () => {
      previousFocusRef.current?.focus?.();
    };
  }, [open]);

  useEffect(() => {
    if (!open || !caseId) return;
    let active = true;
    getCaseAudit(caseId, 500)
      .then((res) => {
        if (!active) return;
        setEntries(res);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setError({
            message: err.message,
            code: err.code,
            status: err.status || undefined,
          });
        } else {
          setError({
            message:
              err instanceof Error ? err.message : "Could not load audit log.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, caseId, refreshKey]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && !suppressEscape) {
        onClose();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, suppressEscape, onClose]);

  const filtered = useMemo(
    () => entries.filter((entry) => matchesFilter(entry, filter)),
    [entries, filter],
  );

  if (!open) return null;

  return (
    <div className="no-print fixed inset-0 z-40 flex justify-end">
      <div
        className="fixed inset-0 bg-black/65 backdrop-blur-[2px]"
        aria-hidden="true"
        onClick={onClose}
      />

      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="audit-drawer-title"
        className="relative z-10 flex h-full w-full max-w-[520px] flex-col border-l border-[#24242C] bg-[#141419] shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#22222A] bg-[#0E0E12] px-5 py-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <History className="h-4 w-4 text-[#A1A1AA]" aria-hidden="true" />
              <h2
                id="audit-drawer-title"
                className="text-base font-semibold text-[#F4F4F6]"
              >
                Case Audit Log
              </h2>
            </div>
            <p className="text-xs text-[#A1A1AA]">
              Immutable record of uploads, views, pipeline runs, and officer decisions.
            </p>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={loadAudit}
              disabled={loading}
              aria-label="Refresh audit log"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
            </button>
            <button
              ref={closeBtnRef}
              type="button"
              onClick={onClose}
              aria-label="Close audit log"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Filter Chips */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#22222A] px-5 py-3">
          <div
            role="group"
            aria-label="Filter audit entries"
            className="flex flex-wrap items-center gap-1.5"
          >
            {(
              [
                { id: "all", label: "All" },
                { id: "decision", label: "Decisions" },
                { id: "pipeline", label: "Pipeline" },
                { id: "file", label: "Files" },
                { id: "view", label: "Views" },
              ] as { id: AuditFilter; label: string }[]
            ).map((opt) => {
              const active = filter === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setFilter(opt.id)}
                  className={`rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors ${
                    active
                      ? "border-[#E53946] bg-[rgba(229,57,70,0.16)] text-[#F4F4F6]"
                      : "border-[#24242C] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          <span className="font-mono text-[11px] text-[#71717A] tabular-nums">
            {filtered.length} entries
          </span>
        </div>

        {/* Entries */}
        <div className="flex-1 overflow-y-auto p-5">
          {loading && entries.length === 0 ? (
            <div className="flex min-h-[200px] items-center justify-center">
              <Spinner label="Loading audit log…" />
            </div>
          ) : error ? (
            <ErrorBox
              title="Could not load audit log"
              message={error.message}
              code={error.code}
              status={error.status}
              onRetry={loadAudit}
            />
          ) : filtered.length === 0 ? (
            <EmptyState
              title="No matching audit entries"
              description="Actions such as file uploads, pipeline runs, source views, and officer decisions are recorded here."
              icon={<History className="h-5 w-5" aria-hidden="true" />}
            />
          ) : (
            <ul className="space-y-2.5">
              {filtered.map((entry) => {
                const detailEntries = Object.entries(entry.details ?? {});
                return (
                  <li
                    key={entry.id}
                    className="rounded-xl border border-[#24242C] bg-[#17171D] p-3.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${
                            entry.actor === "officer"
                              ? "border-[rgba(34,197,94,0.30)] bg-[rgba(34,197,94,0.12)] text-[#4ADE80]"
                              : "border-[#2E2E38] bg-[#141419] text-[#A1A1AA]"
                          }`}
                        >
                          {entry.actor}
                        </span>
                        <span className="font-mono font-semibold text-[#F4F4F6]">
                          {entry.action}
                        </span>
                        {entry.target_type && (
                          <span className="font-mono text-[#71717A]">
                            · {entry.target_type}
                            {entry.target_id
                              ? ` ${shortenId(entry.target_id)}`
                              : ""}
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-[#71717A] tabular-nums">
                        {formatIsoTimestamp(entry.timestamp, timezone)}
                      </span>
                    </div>

                    {detailEntries.length > 0 && (
                      <dl className="mt-2 grid grid-cols-1 gap-1 border-t border-[#22222A] pt-2 text-[11px]">
                        {detailEntries.map(([k, v]) => (
                          <div key={k} className="flex gap-2">
                            <dt className="shrink-0 font-mono text-[#71717A]">
                              {k}:
                            </dt>
                            <dd className="devanagari-text min-w-0 break-all text-[#A1A1AA]">
                              {formatDetailValue(v)}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </aside>
    </div>
  );
}
