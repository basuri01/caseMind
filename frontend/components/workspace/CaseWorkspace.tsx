"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  ChevronDown,
  Clock,
  FileSearch,
  FileSpreadsheet,
  Globe,
  History,
  MessageSquare,
  Network,
  Pencil,
  Play,
  Printer,
  RotateCw,
} from "lucide-react";
import type {
  CaseOut,
  CitationOut,
  DecisionIn,
  EvidenceFileOut,
  FindingOut,
  Locator,
  PipelineStatus,
  TimelineEvent,
} from "@/lib/api-types";
import {
  ApiError,
  decideFinding,
  getCase,
  getFile,
  getFinding,
  getPipelineStatus,
  listFiles,
  runPipeline,
  verifyFinding,
} from "@/lib/api";
import { formatIncidentDate, shortenId } from "@/lib/format";
import {
  ConsoleShell,
  type WorkspaceSection,
} from "@/components/layout/ConsoleShell";
import { DisclaimerBanner } from "@/components/layout/DisclaimerBanner";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { EvidenceTab } from "@/components/evidence/EvidenceTab";
import { FileViewerDrawer } from "@/components/evidence/FileViewerDrawer";
import { TraceabilityPanel } from "@/components/findings/TraceabilityPanel";
import { CorrelationTab } from "@/components/correlation/CorrelationTab";
import { GraphTab } from "@/components/graph/GraphTab";
import { TimelineTab } from "@/components/timeline/TimelineTab";
import { AuditLogDrawer } from "@/components/workspace/AuditLogDrawer";
import { EditCaseModal } from "@/components/workspace/EditCaseModal";

type WorkspaceTab = Exclude<WorkspaceSection, "cases">;

interface TabDef {
  id: WorkspaceTab;
  label: string;
  phase?: string;
  icon: typeof FileSearch;
}

const TABS: TabDef[] = [
  { id: "evidence", label: "Evidence", icon: FileSearch },
  { id: "timeline", label: "Timeline", icon: Clock },
  { id: "graph", label: "Graph", icon: Network },
  {
    id: "correlation",
    label: "Contradictions & Gaps",
    icon: AlertTriangle,
  },
  { id: "report", label: "Report", phase: "F5", icon: FileSpreadsheet },
  { id: "ask", label: "Ask", phase: "F5", icon: MessageSquare },
];

function parseTab(raw: string | null): WorkspaceTab {
  if (
    raw === "timeline" ||
    raw === "graph" ||
    raw === "correlation" ||
    raw === "report" ||
    raw === "ask"
  ) {
    return raw;
  }
  return "evidence";
}

export function CaseWorkspace({ caseId }: { caseId: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeTab = parseTab(searchParams.get("tab"));

  const [caseData, setCaseData] = useState<CaseOut | null>(null);
  const [files, setFiles] = useState<EvidenceFileOut[]>([]);
  const [pipelineStatusData, setPipelineStatusData] =
    useState<PipelineStatus | null>(null);
  const [pollingActive, setPollingActive] = useState(false);
  const [timelineRefreshKey, setTimelineRefreshKey] = useState(0);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [startingRun, setStartingRun] = useState(false);
  const [runError, setRunError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);
  const [runMenuOpen, setRunMenuOpen] = useState(false);
  const runMenuRef = useRef<HTMLDivElement | null>(null);

  const [editOpen, setEditOpen] = useState(false);
  const [auditOpen, setAuditOpen] = useState(false);

  // TraceabilityPanel state
  const [traceabilityOpen, setTraceabilityOpen] = useState(false);
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(
    null,
  );
  const [activeFinding, setActiveFinding] = useState<FindingOut | null>(null);
  const [findingLoading, setFindingLoading] = useState(false);
  const [findingError, setFindingError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  // FileViewerDrawer state (layered above TraceabilityPanel at z-50)
  const [viewerFile, setViewerFile] = useState<EvidenceFileOut | null>(null);
  const [viewerLocator, setViewerLocator] = useState<Locator | null>(null);

  const refreshCaseAndFiles = useCallback(async () => {
    if (!caseId) return;
    const [nextCase, nextFiles] = await Promise.all([
      getCase(caseId),
      listFiles(caseId),
    ]);
    setCaseData(nextCase);
    setFiles(nextFiles);
    setTimelineRefreshKey((k) => k + 1);
  }, [caseId]);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setLoadError(null);
    try {
      const [c, f, st] = await Promise.all([
        getCase(caseId),
        listFiles(caseId),
        getPipelineStatus(caseId).catch(() => null),
      ]);
      setCaseData(c);
      setFiles(f);
      setPipelineStatusData(st);
      if (c.pipeline_status === "running" || st?.running) {
        setPollingActive(true);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setLoadError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setLoadError({
          message: err instanceof Error ? err.message : "Failed to load case.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  // Initial load on mount / caseId change
  useEffect(() => {
    if (!caseId) return;
    let active = true;

    Promise.all([
      getCase(caseId),
      listFiles(caseId),
      getPipelineStatus(caseId).catch(() => null),
    ])
      .then(([c, f, st]) => {
        if (!active) return;
        setCaseData(c);
        setFiles(f);
        setPipelineStatusData(st);
        setLoadError(null);
        if (c.pipeline_status === "running" || st?.running) {
          setPollingActive(true);
        }
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError({
            message: err.message,
            code: err.code,
            status: err.status || undefined,
          });
        } else {
          setLoadError({
            message:
              err instanceof Error ? err.message : "Failed to load case.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [caseId]);

  // Non-overlapping recursive 2-second pipeline status polling
  useEffect(() => {
    if (!pollingActive || !caseId) return;

    let cancelled = false;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    const controller = new AbortController();

    async function poll() {
      if (cancelled) return;
      try {
        const statusRes = await getPipelineStatus(caseId, controller.signal);
        if (cancelled) return;
        setPipelineStatusData(statusRes);

        if (statusRes.running) {
          timerId = setTimeout(poll, 2000);
        } else {
          setPollingActive(false);
          await refreshCaseAndFiles();
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof Error && err.name === "AbortError") return;
        timerId = setTimeout(poll, 3000);
      }
    }

    timerId = setTimeout(poll, 2000);

    return () => {
      cancelled = true;
      if (timerId !== null) clearTimeout(timerId);
      controller.abort();
    };
  }, [pollingActive, caseId, refreshCaseAndFiles]);

  // Close Run analysis dropdown on outside click or Escape
  useEffect(() => {
    if (!runMenuOpen) return;
    function onPointerDown(e: PointerEvent) {
      if (!runMenuRef.current?.contains(e.target as Node)) {
        setRunMenuOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setRunMenuOpen(false);
    }
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [runMenuOpen]);

  async function handleRunPipeline(force: boolean) {
    if (startingRun || pollingActive) return;
    setRunMenuOpen(false);
    setRunError(null);
    setStartingRun(true);

    try {
      await runPipeline(caseId, force);
      const initialStatus = await getPipelineStatus(caseId).catch(() => null);
      if (initialStatus) {
        setPipelineStatusData(initialStatus);
      }
      setPollingActive(true);
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.status === 409 &&
        err.code === "pipeline_running"
      ) {
        setPollingActive(true);
        return;
      }
      if (err instanceof ApiError) {
        setRunError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setRunError({
          message:
            err instanceof Error
              ? err.message
              : "Failed to start pipeline run.",
        });
      }
    } finally {
      setStartingRun(false);
    }
  }

  function handleSelectTab(tab: WorkspaceTab) {
    const nextUrl =
      tab === "evidence" ? `/cases/${caseId}` : `/cases/${caseId}?tab=${tab}`;
    router.replace(nextUrl, { scroll: false });
  }

  const openFindingTraceability = useCallback(
    async (findingId: string) => {
      setAuditOpen(false);
      setTraceabilityOpen(true);
      setSelectedFindingId(findingId);
      setActiveFinding(null);
      setFindingError(null);
      setFindingLoading(true);
      try {
        const finding = await getFinding(caseId, findingId);
        setActiveFinding(finding);
      } catch (err) {
        if (err instanceof ApiError) {
          setFindingError({
            message: err.message,
            code: err.code,
            status: err.status || undefined,
          });
        } else {
          setFindingError({
            message:
              err instanceof Error
                ? err.message
                : "Failed to load finding details.",
          });
        }
      } finally {
        setFindingLoading(false);
      }
    },
    [caseId],
  );

  async function handleDecideFinding(findingId: string, payload: DecisionIn) {
    const updated = await decideFinding(caseId, findingId, payload);
    setActiveFinding(updated);
    setTimelineRefreshKey((k) => k + 1);
  }

  async function handleVerifyFinding(findingId: string, media: boolean) {
    const updated = await verifyFinding(caseId, findingId, media);
    setActiveFinding(updated);
    setTimelineRefreshKey((k) => k + 1);
  }

  async function openFileByIdAndLocator(
    fileId: string,
    locator: Locator | null,
  ) {
    let target = files.find((f) => f.id === fileId) ?? null;
    if (!target) {
      try {
        target = await getFile(caseId, fileId);
      } catch {
        return;
      }
    }
    setViewerLocator(locator);
    setViewerFile(target);
  }

  function handleOpenCitationSource(citation: CitationOut) {
    openFileByIdAndLocator(citation.file_id, citation.locator);
  }

  function handleOpenTimelineEventSource(event: TimelineEvent) {
    if (!event.file_id) return;
    openFileByIdAndLocator(event.file_id, event.locator ?? null);
  }

  const pipelineRunning =
    pollingActive || Boolean(pipelineStatusData?.running);
  const currentPipelineStatus =
    pipelineStatusData?.status ?? caseData?.pipeline_status;

  return (
    <ConsoleShell
      activeSection={activeTab}
      caseId={caseId}
      caseTitle={caseData?.title}
      caseDate={caseData?.incident_date}
      pipelineStatus={currentPipelineStatus}
      enabledTabs={[
        "cases",
        "evidence",
        "timeline",
        "graph",
        "correlation",
        "report",
        "ask",
      ]}
    >
      <div className="mx-auto max-w-7xl space-y-5">
        <div className="no-print flex items-center justify-between gap-3">
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#A1A1AA] hover:text-[#F4F4F6]"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Back to all cases</span>
          </Link>
        </div>

        {loading ? (
          <div className="flex min-h-[260px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
            <Spinner size="md" label="Loading case workspace…" />
          </div>
        ) : loadError ? (
          <div className="space-y-4">
            <DisclaimerBanner />
            <ErrorBox
              title="Case unavailable"
              message={loadError.message}
              code={loadError.code}
              status={loadError.status}
              onRetry={loadWorkspace}
            />
          </div>
        ) : caseData ? (
          <>
            {/* Case Workspace Header */}
            <header className="print-surface rounded-2xl border border-[#24242C] bg-[#141419] p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 space-y-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h1 className="devanagari-text text-xl font-semibold tracking-tight text-[#F4F4F6]">
                      {caseData.title}
                    </h1>
                    {currentPipelineStatus && (
                      <StatusBadge
                        status={currentPipelineStatus}
                        kind="pipeline"
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => setEditOpen(true)}
                      aria-label="Edit case metadata"
                      className="no-print inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6]"
                    >
                      <Pencil className="h-3 w-3" aria-hidden="true" />
                      <span>Edit date / tz</span>
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[#A1A1AA]">
                    <span className="font-mono tabular-nums">
                      ID {shortenId(caseData.id)}
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                      <Calendar
                        className="h-3.5 w-3.5 text-[#71717A]"
                        aria-hidden="true"
                      />
                      {formatIncidentDate(caseData.incident_date)}
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono">
                      <Globe
                        className="h-3.5 w-3.5 text-[#71717A]"
                        aria-hidden="true"
                      />
                      {caseData.timezone}
                    </span>
                    <span className="tabular-nums">
                      {files.length} files · {caseData.finding_count} findings
                    </span>
                  </div>
                </div>

                {/* Action cluster: Audit log, Print view, and Run analysis */}
                <div className="no-print flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setTraceabilityOpen(false);
                      setAuditOpen(true);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3 py-2 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
                  >
                    <History className="h-3.5 w-3.5 text-[#A1A1AA]" aria-hidden="true" />
                    <span>Audit log</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => window.print()}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3 py-2 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
                  >
                    <Printer className="h-3.5 w-3.5 text-[#A1A1AA]" aria-hidden="true" />
                    <span>Print view</span>
                  </button>

                  {/* Primary Run analysis split button */}
                  <div ref={runMenuRef} className="relative inline-flex">
                  <button
                    type="button"
                    disabled={startingRun || pipelineRunning || files.length === 0}
                    onClick={() => handleRunPipeline(false)}
                    className="inline-flex items-center gap-2 rounded-l-xl bg-[#E53946] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#D12E3B] disabled:cursor-not-allowed disabled:opacity-55"
                  >
                    {startingRun || pipelineRunning ? (
                      <Spinner
                        size="sm"
                        label={pipelineRunning ? "Running…" : "Starting…"}
                        className="text-white"
                      />
                    ) : (
                      <>
                        <Play className="h-4 w-4" aria-hidden="true" />
                        <span>Run analysis</span>
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    disabled={startingRun || pipelineRunning || files.length === 0}
                    aria-label="More analysis run options"
                    aria-haspopup="menu"
                    aria-expanded={runMenuOpen}
                    onClick={() => setRunMenuOpen((v) => !v)}
                    className="inline-flex items-center justify-center rounded-r-xl border-l border-black/25 bg-[#E53946] px-2.5 py-2 text-white transition-colors hover:bg-[#D12E3B] disabled:cursor-not-allowed disabled:opacity-55"
                  >
                    <ChevronDown className="h-4 w-4" aria-hidden="true" />
                  </button>

                  {runMenuOpen && (
                    <div
                      role="menu"
                      aria-label="Analysis run options"
                      className="absolute right-0 top-full z-30 mt-2 w-60 rounded-xl border border-[#2E2E38] bg-[#1C1C23] p-1.5 shadow-xl"
                    >
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => handleRunPipeline(true)}
                        className="flex w-full items-start gap-2.5 rounded-lg px-3 py-2 text-left text-xs text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
                      >
                        <RotateCw
                          className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#F5B942]"
                          aria-hidden="true"
                        />
                        <span>
                          <span className="block font-semibold">
                            Force re-run (bypass cache)
                          </span>
                          <span className="mt-0.5 block text-[11px] text-[#A1A1AA]">
                            Re-extracts all files without reading the Gemini response cache.
                          </span>
                        </span>
                      </button>
                    </div>
                  )}
                  </div>
                </div>
              </div>

              {runError && (
                <ErrorBox
                  className="mt-4"
                  title="Could not start analysis"
                  message={runError.message}
                  code={runError.code}
                  status={runError.status}
                />
              )}
            </header>

            <DisclaimerBanner />

            {/* Single-row Tab Navigation */}
            <nav
              aria-label="Case workspace tabs"
              className="no-print flex overflow-x-auto border-b border-[#22222A]"
            >
              {TABS.map((tab) => {
                const Icon = tab.icon;
                const isSelected = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    aria-current={isSelected ? "page" : undefined}
                    onClick={() => handleSelectTab(tab.id)}
                    className={`relative inline-flex flex-none items-center gap-2 px-4 py-3 text-sm font-medium whitespace-nowrap transition-colors ${
                      isSelected
                        ? "text-[#F4F4F6] after:absolute after:inset-x-0 after:bottom-0 after:h-[2px] after:bg-[#E53946]"
                        : "text-[#A1A1AA] hover:text-[#F4F4F6]"
                    }`}
                  >
                    <Icon className="h-4 w-4" aria-hidden="true" />
                    <span>{tab.label}</span>
                    {tab.phase && (
                      <span className="rounded bg-[#1C1C23] px-1.5 py-0.5 font-mono text-[10px] text-[#71717A]">
                        {tab.phase}
                      </span>
                    )}
                  </button>
                );
              })}
            </nav>

            {/* Active Tab Body */}
            {activeTab === "evidence" ? (
              <EvidenceTab
                caseId={caseId}
                timezone={caseData.timezone}
                files={files}
                pipelineStatusData={pipelineStatusData}
                pipelineRunning={pipelineRunning}
                onFilesChanged={refreshCaseAndFiles}
                onOpenViewer={(file) => {
                  setViewerLocator(null);
                  setViewerFile(file);
                }}
              />
            ) : activeTab === "timeline" ? (
              <TimelineTab
                caseId={caseId}
                files={files}
                pipelineStatus={currentPipelineStatus}
                refreshKey={timelineRefreshKey}
                onSelectFinding={openFindingTraceability}
                onOpenSourceEvent={handleOpenTimelineEventSource}
              />
            ) : activeTab === "graph" ? (
              <GraphTab
                caseId={caseId}
                files={files}
                pipelineStatus={currentPipelineStatus}
                refreshKey={timelineRefreshKey}
                onSelectFinding={openFindingTraceability}
                onOpenFile={(file) => {
                  setViewerLocator(null);
                  setViewerFile(file);
                }}
              />
            ) : activeTab === "correlation" ? (
              <CorrelationTab
                caseId={caseId}
                pipelineStatus={currentPipelineStatus}
                refreshKey={timelineRefreshKey}
                onSelectFinding={openFindingTraceability}
                onDecide={handleDecideFinding}
                onOpenSource={handleOpenCitationSource}
              />
            ) : (
              <EmptyState
                title={`${TABS.find((t) => t.id === activeTab)?.label} tab awaiting backend Phase 6`}
                description="This tab requires the Phase 6 Report / Ask endpoints not yet published in docs/api/openapi.json (v0.5.0). Requested contract shapes are documented in frontend/API_REQUESTS.md."
                action={
                  <button
                    type="button"
                    onClick={() => handleSelectTab("correlation")}
                    className="rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-4 py-2 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                  >
                    Go to Contradictions &amp; Gaps
                  </button>
                }
              />
            )}
          </>
        ) : null}
      </div>

      {editOpen && caseData && (
        <EditCaseModal
          caseData={caseData}
          onClose={() => setEditOpen(false)}
          onUpdated={(updated) => {
            setCaseData(updated);
            setEditOpen(false);
            setTimelineRefreshKey((k) => k + 1);
          }}
        />
      )}

      <TraceabilityPanel
        open={traceabilityOpen}
        finding={activeFinding}
        loading={findingLoading}
        error={findingError}
        onRetryLoad={
          selectedFindingId
            ? () => openFindingTraceability(selectedFindingId)
            : undefined
        }
        onClose={() => {
          setTraceabilityOpen(false);
          setSelectedFindingId(null);
          setActiveFinding(null);
          setFindingError(null);
        }}
        onDecide={handleDecideFinding}
        onVerify={handleVerifyFinding}
        onOpenSource={handleOpenCitationSource}
        suppressEscape={Boolean(viewerFile)}
        timezone={caseData?.timezone}
      />

      <FileViewerDrawer
        caseId={caseId}
        file={viewerFile}
        locator={viewerLocator}
        onClose={() => {
          setViewerFile(null);
          setViewerLocator(null);
        }}
      />

      {caseData && (
        <AuditLogDrawer
          open={auditOpen}
          caseId={caseId}
          timezone={caseData.timezone}
          refreshKey={timelineRefreshKey}
          suppressEscape={Boolean(viewerFile || traceabilityOpen)}
          onClose={() => setAuditOpen(false)}
        />
      )}
    </ConsoleShell>
  );
}
