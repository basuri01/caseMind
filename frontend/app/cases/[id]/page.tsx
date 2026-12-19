"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Calendar,
  FileSearch,
  Globe,
  Play,
} from "lucide-react";
import type { CaseOut } from "@/lib/api-types";
import { ApiError, getCase } from "@/lib/api";
import {
  formatIncidentDate,
  formatIsoTimestamp,
  shortenId,
} from "@/lib/format";
import { ConsoleShell } from "@/components/layout/ConsoleShell";
import { DisclaimerBanner } from "@/components/layout/DisclaimerBanner";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

export default function CaseWorkspaceStubPage() {
  const params = useParams<{ id: string }>();
  const caseId = params?.id ?? "";

  const [caseData, setCaseData] = useState<CaseOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const loadCase = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getCase(caseId);
      setCaseData(data);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setError({
          message: err instanceof Error ? err.message : "Failed to load case.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    if (!caseId) return;
    let active = true;
    getCase(caseId)
      .then((data) => {
        if (!active) return;
        setCaseData(data);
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

  return (
    <ConsoleShell
      activeSection="evidence"
      caseId={caseId}
      caseTitle={caseData?.title}
      caseDate={caseData?.incident_date}
      pipelineStatus={caseData?.pipeline_status}
      enabledTabs={["cases", "evidence"]}
    >
      <div className="mx-auto max-w-6xl space-y-5">
        <div className="flex items-center justify-between gap-3">
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#A1A1AA] hover:text-[#F4F4F6]"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Back to all cases</span>
          </Link>
        </div>

        {loading ? (
          <div className="flex min-h-[240px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
            <Spinner size="md" label="Loading case workspace…" />
          </div>
        ) : error ? (
          <div className="space-y-4">
            <DisclaimerBanner />
            <ErrorBox
              title="Case unavailable"
              message={error.message}
              code={error.code}
              status={error.status}
              onRetry={loadCase}
            />
          </div>
        ) : caseData ? (
          <>
            {/* Case Workspace Header */}
            <header className="rounded-2xl border border-[#24242C] bg-[#141419] p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h1 className="devanagari-text text-xl font-semibold tracking-tight text-[#F4F4F6]">
                      {caseData.title}
                    </h1>
                    <StatusBadge
                      status={caseData.pipeline_status}
                      kind="pipeline"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[#A1A1AA]">
                    <span className="font-mono tabular-nums">
                      ID {shortenId(caseData.id)}
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                      <Calendar className="h-3.5 w-3.5 text-[#71717A]" aria-hidden="true" />
                      {formatIncidentDate(caseData.incident_date)}
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono">
                      <Globe className="h-3.5 w-3.5 text-[#71717A]" aria-hidden="true" />
                      {caseData.timezone}
                    </span>
                    <span className="tabular-nums">
                      {caseData.file_count} files · {caseData.finding_count} findings
                    </span>
                  </div>
                </div>

                <button
                  type="button"
                  disabled
                  title="Pipeline execution controls will be enabled in Phase F2"
                  className="inline-flex cursor-not-allowed items-center gap-2 rounded-xl bg-[#E53946]/50 px-4 py-2 text-sm font-semibold text-white/75"
                >
                  <Play className="h-4 w-4" aria-hidden="true" />
                  <span>Run analysis (Phase F2)</span>
                </button>
              </div>
            </header>

            <DisclaimerBanner />

            {/* Phase F1 Stub Body */}
            <section
              aria-label="Workspace preview"
              className="grid grid-cols-1 gap-4 lg:grid-cols-3"
            >
              <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-6 lg:col-span-2">
                <div className="flex items-start gap-3.5">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#2E2E38] bg-[#1C1C23] text-[#F4F4F6]">
                    <FileSearch className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <div className="space-y-2">
                    <h2 className="text-base font-semibold text-[#F4F4F6]">
                      Evidence workspace coming in Phase F2
                    </h2>
                    <p className="text-sm text-[#A1A1AA]">
                      This Phase F1 stub confirms case routing and API connectivity for{" "}
                      <span className="font-mono text-[#F4F4F6]">{caseData.id}</span>.
                      Upcoming phases will populate this workspace:
                    </p>
                    <ul className="mt-3 space-y-1.5 text-xs text-[#A1A1AA]">
                      <li>
                        <span className="font-semibold text-[#F4F4F6]">Phase F2:</span>{" "}
                        Evidence upload, SHA-256 verification, pipeline polling, clock offsets, and file viewer.
                      </li>
                      <li>
                        <span className="font-semibold text-[#F4F4F6]">Phase F3:</span>{" "}
                        Chronological timeline, TraceabilityPanel drawer, and officer Approve / Reject decisions.
                      </li>
                      <li>
                        <span className="font-semibold text-[#F4F4F6]">Phase F4:</span>{" "}
                        React Flow evidence graph and side-by-side Contradictions &amp; Gaps view.
                      </li>
                      <li>
                        <span className="font-semibold text-[#F4F4F6]">Phase F5:</span>{" "}
                        Cited investigation report (with print/PDF) and Ask CaseMind Q&amp;A.
                      </li>
                    </ul>
                  </div>
                </div>
              </div>

              <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-5">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                  Case Record
                </h2>
                <dl className="mt-3 space-y-3 text-xs">
                  <div className="flex items-center justify-between gap-2 border-b border-[#22222A] pb-2">
                    <dt className="text-[#71717A]">Case ID</dt>
                    <dd className="font-mono text-[#F4F4F6] tabular-nums">
                      {shortenId(caseData.id)}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2 border-b border-[#22222A] pb-2">
                    <dt className="text-[#71717A]">Created</dt>
                    <dd className="text-[#F4F4F6] tabular-nums">
                      {formatIsoTimestamp(caseData.created_at, caseData.timezone)}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2 border-b border-[#22222A] pb-2">
                    <dt className="text-[#71717A]">Evidence files</dt>
                    <dd className="font-mono text-[#F4F4F6] tabular-nums">
                      {caseData.file_count}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-[#71717A]">Findings</dt>
                    <dd className="font-mono text-[#F4F4F6] tabular-nums">
                      {caseData.finding_count}
                    </dd>
                  </div>
                </dl>
              </div>
            </section>
          </>
        ) : null}
      </div>
    </ConsoleShell>
  );
}
