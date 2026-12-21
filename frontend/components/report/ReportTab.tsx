"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  FileSpreadsheet,
  PanelRightOpen,
  Printer,
  RefreshCw,
  RotateCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import type {
  ClaimCitation,
  PipelineStatusCode,
  ReportClaim,
  ReportOut,
} from "@/lib/api-types";
import {
  ApiError,
  generateReport,
  getReport,
  getReportMarkdownUrl,
} from "@/lib/api";
import {
  formatIncidentDate,
  formatIsoTimestamp,
  shortenId,
} from "@/lib/format";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { HashDisplay } from "@/components/ui/HashDisplay";
import { SourceChip } from "@/components/ui/SourceChip";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface ReportTabProps {
  caseId: string;
  pipelineStatus?: PipelineStatusCode;
  onSelectFinding: (findingId: string) => void;
  onOpenCitation: (citation: ClaimCitation) => void;
  onGoToEvidence: () => void;
}

function labelBadgeClass(label: string): string {
  const lower = label.toLowerCase();
  if (lower.includes("failed")) {
    return "border-[rgba(229,57,70,0.40)] bg-[rgba(229,57,70,0.16)] text-[#FF6B76]";
  }
  if (
    lower.includes("pending") ||
    lower.includes("unverified") ||
    lower.includes("inference")
  ) {
    return "border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] text-[#F5B942]";
  }
  return "border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA]";
}

function ClaimCard({
  claim,
  onSelectFinding,
  onOpenCitation,
}: {
  claim: ReportClaim;
  onSelectFinding: (findingId: string) => void;
  onOpenCitation: (citation: ClaimCitation) => void;
}) {
  const hasFailed = claim.verification_status === "failed";

  return (
    <article
      className={`rounded-2xl border border-[#24242C] bg-[#141419] p-4 ${
        hasFailed ? "contradiction-wash border-[rgba(229,57,70,0.40)]" : ""
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="devanagari-text flex-1 text-sm font-medium text-[#F4F4F6]">
          {claim.text}
        </p>

        <div className="no-print flex shrink-0 flex-wrap items-center gap-1.5">
          {claim.finding_ids.map((fid) => (
            <button
              key={fid}
              type="button"
              onClick={() => onSelectFinding(fid)}
              className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 font-mono text-[11px] font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
              title={`Inspect finding ${fid}`}
            >
              <PanelRightOpen className="h-3 w-3" aria-hidden="true" />
              <span>Finding {shortenId(fid)}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Labels & verification status */}
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        <StatusBadge status={claim.verification_status} kind="verification" />
        {claim.labels.map((lbl) => (
          <span
            key={lbl}
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${labelBadgeClass(
              lbl,
            )}`}
          >
            {lbl}
          </span>
        ))}
      </div>

      {/* Code checks */}
      {claim.checks.length > 0 && (
        <div className="mt-2.5 flex flex-wrap gap-2">
          {claim.checks.map((chk, idx) => (
            <span
              key={idx}
              className="inline-flex items-center gap-1 rounded-md border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.10)] px-2.5 py-0.5 text-[11px] text-[#F5B942]"
            >
              <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>{chk}</span>
            </span>
          ))}
        </div>
      )}

      {/* Citations */}
      {claim.citations.length > 0 && (
        <ul className="mt-3 grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {claim.citations.map((cit, idx) => (
            <li
              key={`${cit.id}-${idx}`}
              className="flex flex-col justify-between gap-2 rounded-xl border border-[#24242C] bg-[#0E0E12] p-3 text-xs"
            >
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <SourceChip
                    filename={cit.filename}
                    fileType={cit.file_type}
                    location={cit.location}
                    onClick={() => onOpenCitation(cit)}
                  />
                  <StatusBadge
                    status={cit.verification_status}
                    kind="verification"
                  />
                </div>
                {cit.claim && (
                  <p className="text-[#A1A1AA]">{cit.claim}</p>
                )}
                {cit.quoted_snippet && (
                  <blockquote className="devanagari-text rounded-lg border border-[#24242C] bg-[#141419] px-2.5 py-1.5 text-[#F4F4F6]">
                    &ldquo;{cit.quoted_snippet}&rdquo;
                  </blockquote>
                )}
                {cit.verification_note && (
                  <p className="text-[11px] text-[#71717A]">
                    <ShieldCheck
                      className="mr-1 inline h-3 w-3"
                      aria-hidden="true"
                    />
                    {cit.verification_note}
                  </p>
                )}
              </div>

              <div className="no-print flex items-center justify-end gap-2 pt-1">
                {cit.finding_id && (
                  <button
                    type="button"
                    onClick={() => onSelectFinding(cit.finding_id!)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2 py-1 text-[11px] font-medium text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
                  >
                    <PanelRightOpen className="h-3 w-3" aria-hidden="true" />
                    <span>Traceability</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onOpenCitation(cit)}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-[11px] font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                >
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  <span>Open source</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

export function ReportTab({
  caseId,
  pipelineStatus,
  onSelectFinding,
  onOpenCitation,
  onGoToEvidence,
}: ReportTabProps) {
  const [report, setReport] = useState<ReportOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [generating, setGenerating] = useState(false);
  const [genMenuOpen, setGenMenuOpen] = useState(false);
  const genMenuRef = useRef<HTMLDivElement | null>(null);

  const [filesExpanded, setFilesExpanded] = useState(false);
  const [droppedExpanded, setDroppedExpanded] = useState(false);

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    setErrorCode(null);
    try {
      const res = await getReport(caseId);
      setReport(res);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorCode(err.code);
        setError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setError({
          message:
            err instanceof Error ? err.message : "Failed to load report.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    let active = true;
    getReport(caseId)
      .then((res) => {
        if (!active) return;
        setReport(res);
        setError(null);
        setErrorCode(null);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setErrorCode(err.code);
          setError({
            message: err.message,
            code: err.code,
            status: err.status || undefined,
          });
        } else {
          setError({
            message:
              err instanceof Error ? err.message : "Failed to load report.",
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

  useEffect(() => {
    if (!genMenuOpen) return;
    function onPointerDown(e: PointerEvent) {
      if (!genMenuRef.current?.contains(e.target as Node)) {
        setGenMenuOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setGenMenuOpen(false);
    }
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [genMenuOpen]);

  async function handleGenerate(force: boolean) {
    if (generating) return;
    setGenMenuOpen(false);
    setGenerating(true);
    setError(null);
    setErrorCode(null);
    try {
      const next = await generateReport(caseId, force);
      setReport(next);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorCode(err.code);
        setError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setError({
          message:
            err instanceof Error ? err.message : "Could not generate report.",
        });
      }
    } finally {
      setGenerating(false);
    }
  }

  if (loading && !report) {
    return (
      <div className="flex min-h-[260px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
        <Spinner size="md" label="Loading case report…" />
      </div>
    );
  }

  const isNotReady =
    errorCode === "not_ready" || pipelineStatus === "not_run";
  const isNoReportYet = errorCode === "not_available" && !report;

  if (isNotReady && !report) {
    return (
      <EmptyState
        title="Analysis required before generating a report"
        description="Run the evidence analysis pipeline first so extracted events, contradictions, and gaps are available."
        icon={<FileSpreadsheet className="h-5 w-5" aria-hidden="true" />}
        action={
          <button
            type="button"
            onClick={onGoToEvidence}
            className="rounded-xl bg-[#E53946] px-4 py-2 text-xs font-semibold text-white hover:bg-[#D12E3B]"
          >
            Go to Evidence tab
          </button>
        }
      />
    );
  }

  if (isNoReportYet) {
    return (
      <EmptyState
        title="No report generated yet"
        description="Generate a cited investigative report from verified findings, timeline events, contradictions, and gaps."
        icon={<FileSpreadsheet className="h-5 w-5" aria-hidden="true" />}
        action={
          <button
            type="button"
            disabled={generating}
            onClick={() => handleGenerate(false)}
            className="inline-flex items-center gap-2 rounded-xl bg-[#E53946] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#D12E3B] disabled:opacity-60"
          >
            {generating ? (
              <Spinner
                size="sm"
                label="Generating report (30–90 s in live mode)…"
                className="text-white"
              />
            ) : (
              <>
                <Sparkles className="h-4 w-4" aria-hidden="true" />
                <span>Generate report</span>
              </>
            )}
          </button>
        }
      />
    );
  }

  if (error && !report) {
    return (
      <ErrorBox
        title="Could not load report"
        message={error.message}
        code={error.code}
        status={error.status}
        onRetry={loadReport}
      />
    );
  }

  if (!report) return null;

  const markdownUrl = getReportMarkdownUrl(caseId);

  return (
    <div className="space-y-5">
      {/* Action Toolbar */}
      <div className="no-print flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#24242C] bg-[#141419] p-4">
        <div className="space-y-0.5 text-xs">
          <p className="font-semibold text-[#F4F4F6]">
            Generated Case Report Snapshot
          </p>
          <p className="text-[#A1A1AA] tabular-nums">
            Created {formatIsoTimestamp(report.created_at, report.timezone)} ·
            Model: <span className="font-mono">{report.model ?? "—"}</span> ·
            Pending review: {report.pending_review_count} · Excluded rejected:{" "}
            {report.excluded_rejected}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={markdownUrl}
            download
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3 py-2 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Download Markdown</span>
          </a>

          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3 py-2 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
          >
            <Printer className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Print / Save PDF</span>
          </button>

          <div ref={genMenuRef} className="relative inline-flex">
            <button
              type="button"
              disabled={generating}
              onClick={() => handleGenerate(false)}
              className="inline-flex items-center gap-2 rounded-l-xl bg-[#E53946] px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#D12E3B] disabled:opacity-60"
            >
              {generating ? (
                <Spinner
                  size="sm"
                  label="Generating (30–90 s)…"
                  className="text-white"
                />
              ) : (
                <>
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Regenerate</span>
                </>
              )}
            </button>
            <button
              type="button"
              disabled={generating}
              aria-label="More report generation options"
              aria-haspopup="menu"
              aria-expanded={genMenuOpen}
              onClick={() => setGenMenuOpen((v) => !v)}
              className="inline-flex items-center justify-center rounded-r-xl border-l border-black/25 bg-[#E53946] px-2 py-2 text-white transition-colors hover:bg-[#D12E3B] disabled:opacity-60"
            >
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
            </button>

            {genMenuOpen && (
              <div
                role="menu"
                aria-label="Report regeneration options"
                className="absolute right-0 top-full z-30 mt-2 w-60 rounded-xl border border-[#2E2E38] bg-[#1C1C23] p-1.5 shadow-xl"
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => handleGenerate(true)}
                  className="flex w-full items-start gap-2.5 rounded-lg px-3 py-2 text-left text-xs text-[#F4F4F6] hover:bg-[#24242D]"
                >
                  <RotateCw
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#F5B942]"
                    aria-hidden="true"
                  />
                  <span>
                    <span className="block font-semibold">
                      Force regenerate (bypass cache)
                    </span>
                    <span className="mt-0.5 block text-[11px] text-[#A1A1AA]">
                      Drafts a fresh report using current officer decisions.
                    </span>
                  </span>
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {error && (
        <ErrorBox
          title="Report action failed"
          message={error.message}
          code={error.code}
          status={error.status}
          onRetry={() => handleGenerate(false)}
        />
      )}

      {/* Printable Report Header */}
      <section
        aria-label="Report metadata"
        className="print-surface rounded-2xl border border-[#24242C] bg-[#141419] p-5"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <h2 className="devanagari-text text-lg font-semibold text-[#F4F4F6]">
              Case Report: {report.case_title}
            </h2>
            <p className="font-mono text-xs text-[#A1A1AA] tabular-nums">
              Incident date: {formatIncidentDate(report.incident_date)} (
              {report.timezone}) · Generated{" "}
              {formatIsoTimestamp(report.created_at, report.timezone)}
            </p>
          </div>

          <div className="flex flex-wrap gap-2 text-xs tabular-nums">
            <span className="rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.12)] px-2.5 py-0.5 font-medium text-[#F5B942]">
              {report.pending_review_count} cited findings pending review
            </span>
            <span className="rounded-full border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-0.5 text-[#A1A1AA]">
              {report.excluded_rejected} rejected excluded
            </span>
          </div>
        </div>
      </section>

      {/* Evidence Files & SHA-256 Digest Table */}
      {report.files.length > 0 && (
        <section
          aria-label="Evidence files in report"
          className="print-surface rounded-2xl border border-[#24242C] bg-[#141419]"
        >
          <button
            type="button"
            aria-expanded={filesExpanded}
            onClick={() => setFilesExpanded((v) => !v)}
            className="no-print flex w-full items-center justify-between px-5 py-3.5 text-left text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] hover:text-[#F4F4F6]"
          >
            <span>Evidence Files &amp; SHA-256 ({report.files.length})</span>
            {filesExpanded ? (
              <ChevronUp className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          <div
            className={`${
              filesExpanded ? "block" : "hidden print:block"
            } border-t border-[#22222A] p-4`}
          >
            <h3 className="mb-2 hidden text-xs font-semibold uppercase tracking-wider print:block">
              Evidence Files ({report.files.length})
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#22222A] text-[11px] uppercase text-[#71717A]">
                    <th scope="col" className="py-2 pr-4">
                      File
                    </th>
                    <th scope="col" className="py-2 pr-4">
                      Type
                    </th>
                    <th scope="col" className="py-2">
                      SHA-256
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#22222A]">
                  {report.files.map((f) => (
                    <tr key={f.file_id}>
                      <td className="py-2 pr-4 font-medium text-[#F4F4F6]">
                        {f.filename}
                      </td>
                      <td className="py-2 pr-4 font-mono text-[#A1A1AA]">
                        {f.type}
                      </td>
                      <td className="py-2">
                        <HashDisplay hash={f.sha256} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* Six Report Sections */}
      <div className="space-y-6">
        {report.sections.map((section) => (
          <section
            key={section.key}
            aria-label={section.title}
            className="space-y-3"
          >
            <div className="flex items-center justify-between border-b border-[#22222A] pb-2">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-[#F4F4F6]">
                {section.title}
              </h3>
              <span className="font-mono text-xs text-[#71717A] tabular-nums">
                {section.claims.length}{" "}
                {section.claims.length === 1 ? "claim" : "claims"}
              </span>
            </div>

            {section.claims.length === 0 ? (
              <p className="rounded-2xl border border-[#24242C] bg-[#141419] px-5 py-4 text-xs text-[#71717A]">
                No claims recorded for this section.
              </p>
            ) : (
              <div className="space-y-3">
                {section.claims.map((claim) => (
                  <ClaimCard
                    key={claim.id}
                    claim={claim}
                    onSelectFinding={onSelectFinding}
                    onOpenCitation={onOpenCitation}
                  />
                ))}
              </div>
            )}
          </section>
        ))}
      </div>

      {/* Dropped Draft Claims */}
      {report.dropped_count > 0 && (
        <section
          aria-label="Dropped draft claims"
          className="no-print rounded-2xl border border-[#24242C] bg-[#141419]"
        >
          <button
            type="button"
            aria-expanded={droppedExpanded}
            onClick={() => setDroppedExpanded((v) => !v)}
            className="flex w-full items-center justify-between px-5 py-3.5 text-left text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] hover:text-[#F4F4F6]"
          >
            <span>
              Dropped Draft Claims ({report.dropped_count} removed by safety
              checks)
            </span>
            {droppedExpanded ? (
              <ChevronUp className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          {droppedExpanded && (
            <ul className="space-y-2 border-t border-[#22222A] p-4">
              {report.dropped.map((d, idx) => (
                <li
                  key={idx}
                  className="rounded-xl border border-[#24242C] bg-[#0E0E12] p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-[11px] uppercase text-[#71717A]">
                      {d.section}
                    </span>
                    <span className="rounded border border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.12)] px-2 py-0.5 text-[11px] text-[#FF6B76]">
                      {d.reason}
                    </span>
                  </div>
                  <p className="mt-1.5 text-[#A1A1AA]">{d.text}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
