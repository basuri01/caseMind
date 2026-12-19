"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Calendar,
  FileText,
  FolderPlus,
  Layers,
  Plus,
  RefreshCw,
} from "lucide-react";
import type { CaseOut, PipelineStatusCode } from "@/lib/api-types";
import { ApiError, listCases } from "@/lib/api";
import {
  formatIncidentDate,
  formatIsoTimestamp,
  shortenId,
} from "@/lib/format";
import { ConsoleShell } from "@/components/layout/ConsoleShell";
import { DisclaimerBanner } from "@/components/layout/DisclaimerBanner";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { NewCaseModal } from "./NewCaseModal";

type StatusFilter = "all" | PipelineStatusCode | "attention";

const FILTER_OPTIONS: { id: StatusFilter; label: string }[] = [
  { id: "all", label: "All cases" },
  { id: "done", label: "Completed" },
  { id: "running", label: "Running" },
  { id: "attention", label: "Errors / Failed" },
  { id: "not_run", label: "Not run" },
];

export function CasesListView() {
  const [cases, setCases] = useState<CaseOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [modalOpen, setModalOpen] = useState(false);

  const loadCases = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listCases();
      setCases(data);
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
            err instanceof Error ? err.message : "Failed to load cases.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    listCases()
      .then((data) => {
        if (!active) return;
        setCases(data);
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
              err instanceof Error ? err.message : "Failed to load cases.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const metrics = useMemo(() => {
    let totalFiles = 0;
    let totalFindings = 0;
    let attentionCount = 0;
    for (const c of cases) {
      totalFiles += c.file_count;
      totalFindings += c.finding_count;
      if (
        c.pipeline_status === "running" ||
        c.pipeline_status === "done_with_errors" ||
        c.pipeline_status === "failed"
      ) {
        attentionCount += 1;
      }
    }
    return {
      totalCases: cases.length,
      totalFiles,
      totalFindings,
      attentionCount,
    };
  }, [cases]);

  const filteredCases = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return cases.filter((c) => {
      if (statusFilter === "attention") {
        if (
          c.pipeline_status !== "done_with_errors" &&
          c.pipeline_status !== "failed"
        ) {
          return false;
        }
      } else if (statusFilter !== "all" && c.pipeline_status !== statusFilter) {
        return false;
      }

      if (!q) return true;
      return (
        c.title.toLowerCase().includes(q) ||
        c.id.toLowerCase().includes(q) ||
        (c.incident_date ?? "").toLowerCase().includes(q)
      );
    });
  }, [cases, searchQuery, statusFilter]);

  function handleCreated(created: CaseOut) {
    setCases((prev) => [created, ...prev]);
    setModalOpen(false);
  }

  return (
    <ConsoleShell
      activeSection="cases"
      searchValue={searchQuery}
      onSearchChange={setSearchQuery}
      searchPlaceholder="Search cases by title, ID, or date"
    >
      <div className="mx-auto max-w-7xl space-y-5">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-tight text-[#F4F4F6]">
              Cases
            </h1>
            <p className="text-sm text-[#A1A1AA]">
              Select an investigation workspace or create a new case to upload evidence.
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={loadCases}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3.5 py-2 text-sm font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:opacity-60"
            >
              <RefreshCw
                className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              onClick={() => setModalOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl bg-[#E53946] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#D12E3B]"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span>New case</span>
            </button>
          </div>
        </div>

        <DisclaimerBanner />

        {/* Summary Bento Strip */}
        <section
          aria-label="Case overview metrics"
          className="grid grid-cols-2 gap-3 lg:grid-cols-4"
        >
          <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
            <p className="text-xs font-medium text-[#A1A1AA]">Total cases</p>
            <p className="mt-2 text-2xl font-semibold text-[#F4F4F6] tabular-nums">
              {metrics.totalCases}
            </p>
          </div>

          <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
            <p className="text-xs font-medium text-[#A1A1AA]">Evidence files</p>
            <p className="mt-2 text-2xl font-semibold text-[#F4F4F6] tabular-nums">
              {metrics.totalFiles}
            </p>
          </div>

          <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
            <p className="text-xs font-medium text-[#A1A1AA]">Extracted findings</p>
            <p className="mt-2 text-2xl font-semibold text-[#F4F4F6] tabular-nums">
              {metrics.totalFindings}
            </p>
          </div>

          <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
            <p className="text-xs font-medium text-[#A1A1AA]">
              Active or error runs
            </p>
            <p
              className={`mt-2 text-2xl font-semibold tabular-nums ${
                metrics.attentionCount > 0 ? "text-[#F5B942]" : "text-[#F4F4F6]"
              }`}
            >
              {metrics.attentionCount}
            </p>
          </div>
        </section>

        {/* Filter Chips */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div
            role="group"
            aria-label="Filter cases by pipeline status"
            className="flex flex-wrap items-center gap-2"
          >
            {FILTER_OPTIONS.map((opt) => {
              const active = statusFilter === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setStatusFilter(opt.id)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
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

          <p className="text-xs text-[#71717A] tabular-nums">
            Showing {filteredCases.length} of {cases.length} cases
          </p>
        </div>

        {/* Main Content States */}
        {loading && cases.length === 0 ? (
          <div className="flex min-h-[220px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
            <Spinner size="md" label="Loading cases…" />
          </div>
        ) : error ? (
          <ErrorBox
            title="Could not load cases"
            message={error.message}
            code={error.code}
            status={error.status}
            onRetry={loadCases}
          />
        ) : cases.length === 0 ? (
          <EmptyState
            title="No investigation cases yet"
            description="Create a case to begin uploading documents, photos, audio recordings, and CCTV clips."
            icon={<FolderPlus className="h-5 w-5" aria-hidden="true" />}
            action={
              <button
                type="button"
                onClick={() => setModalOpen(true)}
                className="inline-flex items-center gap-2 rounded-xl bg-[#E53946] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#D12E3B]"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Create first case</span>
              </button>
            }
          />
        ) : filteredCases.length === 0 ? (
          <EmptyState
            title="No matching cases"
            description="Adjust your search query or pipeline status filter."
            action={
              <button
                type="button"
                onClick={() => {
                  setSearchQuery("");
                  setStatusFilter("all");
                }}
                className="rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3.5 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
              >
                Clear filters
              </button>
            }
          />
        ) : (
          <div className="overflow-hidden rounded-2xl border border-[#24242C] bg-[#141419]">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <caption className="visually-hidden">
                  List of CaseMind investigation cases
                </caption>
                <thead>
                  <tr className="border-b border-[#22222A] bg-[#111116] text-[11px] font-semibold uppercase tracking-wider text-[#71717A]">
                    <th scope="col" className="px-5 py-3.5">
                      Case
                    </th>
                    <th scope="col" className="px-4 py-3.5">
                      Incident date
                    </th>
                    <th scope="col" className="px-4 py-3.5 text-right">
                      Files
                    </th>
                    <th scope="col" className="px-4 py-3.5 text-right">
                      Findings
                    </th>
                    <th scope="col" className="px-4 py-3.5">
                      Pipeline status
                    </th>
                    <th scope="col" className="px-4 py-3.5">
                      Created
                    </th>
                    <th scope="col" className="px-5 py-3.5 text-right">
                      Workspace
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#22222A] text-sm">
                  {filteredCases.map((c) => (
                    <tr
                      key={c.id}
                      className="transition-colors hover:bg-[#191920]"
                    >
                      <td className="px-5 py-4">
                        <Link
                          href={`/cases/${c.id}`}
                          className="devanagari-text font-medium text-[#F4F4F6] hover:text-white hover:underline"
                        >
                          {c.title}
                        </Link>
                        <div className="mt-1 flex items-center gap-2 font-mono text-xs text-[#71717A] tabular-nums">
                          <span>ID {shortenId(c.id)}</span>
                          <span aria-hidden="true">·</span>
                          <span>{c.timezone}</span>
                        </div>
                      </td>

                      <td className="whitespace-nowrap px-4 py-4 font-mono text-xs text-[#A1A1AA] tabular-nums">
                        <span className="inline-flex items-center gap-1.5">
                          <Calendar
                            className="h-3.5 w-3.5 text-[#71717A]"
                            aria-hidden="true"
                          />
                          {formatIncidentDate(c.incident_date)}
                        </span>
                      </td>

                      <td className="whitespace-nowrap px-4 py-4 text-right font-mono text-sm text-[#F4F4F6] tabular-nums">
                        <span className="inline-flex items-center justify-end gap-1.5">
                          <FileText
                            className="h-3.5 w-3.5 text-[#71717A]"
                            aria-hidden="true"
                          />
                          {c.file_count}
                        </span>
                      </td>

                      <td className="whitespace-nowrap px-4 py-4 text-right font-mono text-sm text-[#F4F4F6] tabular-nums">
                        <span className="inline-flex items-center justify-end gap-1.5">
                          <Layers
                            className="h-3.5 w-3.5 text-[#71717A]"
                            aria-hidden="true"
                          />
                          {c.finding_count}
                        </span>
                      </td>

                      <td className="whitespace-nowrap px-4 py-4">
                        <StatusBadge
                          status={c.pipeline_status}
                          kind="pipeline"
                        />
                      </td>

                      <td className="whitespace-nowrap px-4 py-4 text-xs text-[#A1A1AA] tabular-nums">
                        {formatIsoTimestamp(c.created_at, c.timezone)}
                      </td>

                      <td className="whitespace-nowrap px-5 py-4 text-right">
                        <Link
                          href={`/cases/${c.id}`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs font-medium text-[#F4F4F6] transition-colors hover:border-[#3E3E4C] hover:bg-[#24242D]"
                        >
                          <span>Open</span>
                          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      <NewCaseModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={handleCreated}
      />
    </ConsoleShell>
  );
}
