"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Calendar,
  CheckCircle2,
  ChevronDown,
  Database,
  FileText,
  FolderPlus,
  Layers,
  Plus,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import type {
  CaseOut,
  PipelineStatusCode,
  SnapshotLoadOut,
  SnapshotOut,
} from "@/lib/api-types";
import { ApiError, listCases, listSnapshots, loadSnapshot } from "@/lib/api";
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

  const [snapshots, setSnapshots] = useState<SnapshotOut[]>([]);
  const [loadingSnapshot, setLoadingSnapshot] = useState(false);
  const [snapshotMenuOpen, setSnapshotMenuOpen] = useState(false);
  const snapshotMenuRef = useRef<HTMLDivElement | null>(null);
  const [loadedSnapshotInfo, setLoadedSnapshotInfo] =
    useState<SnapshotLoadOut | null>(null);
  const [highlightedCaseId, setHighlightedCaseId] = useState<string | null>(
    null,
  );
  const [snapshotError, setSnapshotError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const loadCases = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, snaps] = await Promise.all([
        listCases(),
        listSnapshots().catch(() => []),
      ]);
      setCases(data);
      setSnapshots(snaps);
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
    Promise.all([listCases(), listSnapshots().catch(() => [])])
      .then(([data, snaps]) => {
        if (!active) return;
        setCases(data);
        setSnapshots(snaps);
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

  useEffect(() => {
    if (!snapshotMenuOpen) return;
    function onPointerDown(e: PointerEvent) {
      if (!snapshotMenuRef.current?.contains(e.target as Node)) {
        setSnapshotMenuOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setSnapshotMenuOpen(false);
    }
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [snapshotMenuOpen]);

  async function handleLoadDemoSnapshot(reset: boolean) {
    if (loadingSnapshot) return;
    setSnapshotMenuOpen(false);
    setLoadingSnapshot(true);
    setSnapshotError(null);

    const defaultSnap =
      snapshots.find((s) => s.is_default && s.ok) ??
      snapshots.find((s) => s.ok);

    try {
      const result = await loadSnapshot({
        name: defaultSnap?.name ?? null,
        reset,
      });
      const [nextCases, nextSnaps] = await Promise.all([
        listCases(),
        listSnapshots().catch(() => []),
      ]);
      setCases(nextCases);
      setSnapshots(nextSnaps);
      setLoadedSnapshotInfo(result);
      setHighlightedCaseId(result.case.id);
    } catch (err) {
      if (err instanceof ApiError) {
        setSnapshotError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setSnapshotError({
          message:
            err instanceof Error
              ? err.message
              : "Could not load demo snapshot.",
        });
      }
    } finally {
      setLoadingSnapshot(false);
    }
  }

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

          <div className="flex flex-wrap items-center gap-2.5">
            <div ref={snapshotMenuRef} className="relative inline-flex">
              <button
                type="button"
                disabled={loadingSnapshot}
                onClick={() => handleLoadDemoSnapshot(false)}
                title="Load a ready-analysed demo case snapshot (no AI call)"
                className="inline-flex items-center gap-2 rounded-l-xl border border-[#2E2E38] bg-[#1C1C23] px-3.5 py-2 text-sm font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:opacity-60"
              >
                {loadingSnapshot ? (
                  <Spinner size="sm" label="Loading snapshot…" />
                ) : (
                  <>
                    <Database className="h-4 w-4 text-[#A1A1AA]" aria-hidden="true" />
                    <span>Load demo snapshot</span>
                  </>
                )}
              </button>
              <button
                type="button"
                disabled={loadingSnapshot}
                aria-label="More snapshot options"
                aria-haspopup="menu"
                aria-expanded={snapshotMenuOpen}
                onClick={() => setSnapshotMenuOpen((v) => !v)}
                className="inline-flex items-center justify-center rounded-r-xl border border-l-0 border-[#2E2E38] bg-[#1C1C23] px-2 py-2 text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6] disabled:opacity-60"
              >
                <ChevronDown className="h-4 w-4" aria-hidden="true" />
              </button>

              {snapshotMenuOpen && (
                <div
                  role="menu"
                  aria-label="Demo snapshot options"
                  className="absolute right-0 top-full z-30 mt-2 w-64 rounded-xl border border-[#2E2E38] bg-[#1C1C23] p-1.5 shadow-xl"
                >
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => handleLoadDemoSnapshot(true)}
                    className="flex w-full items-start gap-2.5 rounded-lg px-3 py-2 text-left text-xs text-[#F4F4F6] hover:bg-[#24242D]"
                  >
                    <RotateCcw
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#F5B942]"
                      aria-hidden="true"
                    />
                    <span>
                      <span className="block font-semibold">
                        Reset demo snapshot
                      </span>
                      <span className="mt-0.5 block text-[11px] text-[#A1A1AA]">
                        Removes prior copies loaded from this snapshot and loads a clean copy.
                      </span>
                    </span>
                  </button>
                </div>
              )}
            </div>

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

        {snapshotError && (
          <ErrorBox
            title="Could not load demo snapshot"
            message={snapshotError.message}
            code={snapshotError.code}
            status={snapshotError.status}
            onRetry={() => handleLoadDemoSnapshot(false)}
          />
        )}

        {loadedSnapshotInfo && (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[rgba(34,197,94,0.35)] bg-[rgba(34,197,94,0.10)] px-4 py-3 text-xs"
          >
            <div className="flex items-center gap-2.5 text-[#F4F4F6]">
              <CheckCircle2
                className="h-4 w-4 shrink-0 text-[#4ADE80]"
                aria-hidden="true"
              />
              <span>
                Loaded snapshot{" "}
                <span className="font-mono font-semibold">
                  {loadedSnapshotInfo.snapshot}
                </span>{" "}
                ({loadedSnapshotInfo.integrity.files.length} files{" "}
                {loadedSnapshotInfo.integrity.all_ok
                  ? "verified OK"
                  : "checked"}
                ).
                {loadedSnapshotInfo.removed_case_ids.length > 0
                  ? ` Replaced ${loadedSnapshotInfo.removed_case_ids.length} earlier demo cop${
                      loadedSnapshotInfo.removed_case_ids.length === 1
                        ? "y"
                        : "ies"
                    }.`
                  : ""}
              </span>
            </div>
            <Link
              href={`/cases/${loadedSnapshotInfo.case.id}`}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#22C55E]/20 px-3 py-1 font-semibold text-[#4ADE80] hover:bg-[#22C55E]/30"
            >
              <span>Open demo case</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        )}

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
                  {filteredCases.map((c) => {
                    const isHighlighted = highlightedCaseId === c.id;
                    return (
                    <tr
                      key={c.id}
                      className={`transition-colors hover:bg-[#191920] ${
                        isHighlighted
                          ? "bg-[rgba(34,197,94,0.08)]"
                          : ""
                      }`}
                    >
                      <td className="px-5 py-4">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link
                            href={`/cases/${c.id}`}
                            className="devanagari-text font-medium text-[#F4F4F6] hover:text-white hover:underline"
                          >
                            {c.title}
                          </Link>
                          {isHighlighted && (
                            <span className="rounded-full border border-[rgba(34,197,94,0.35)] bg-[rgba(34,197,94,0.14)] px-2 py-0.5 text-[10px] font-semibold text-[#4ADE80]">
                              Just loaded
                            </span>
                          )}
                        </div>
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
                    );
                  })}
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
