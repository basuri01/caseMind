"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileWarning,
  GitBranch,
  Info,
  PanelRightOpen,
  ShieldCheck,
} from "lucide-react";
import type {
  CitationOut,
  CorrelationOut,
  DecisionIn,
  PipelineStatusCode,
} from "@/lib/api-types";
import { ApiError, getCorrelation } from "@/lib/api";
import { CertaintyBadge } from "@/components/ui/CertaintyBadge";
import { DecisionButtons } from "@/components/ui/DecisionButtons";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { KindBadge } from "@/components/ui/KindBadge";
import { SourceChip } from "@/components/ui/SourceChip";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface CorrelationTabProps {
  caseId: string;
  pipelineStatus?: PipelineStatusCode;
  refreshKey: number;
  onSelectFinding: (findingId: string) => void;
  onDecide: (findingId: string, payload: DecisionIn) => Promise<void>;
  onOpenSource: (citation: CitationOut) => void;
}

function linkTypeLabel(linkType: string | null | undefined): string {
  switch (linkType) {
    case "same_vehicle":
      return "Possible same vehicle";
    case "same_person":
      return "Possible same person";
    case "same_object":
      return "Possible same object";
    case "same_place":
      return "Possible same place";
    default:
      return "Possible link";
  }
}

export function CorrelationTab({
  caseId,
  pipelineStatus,
  refreshKey,
  onSelectFinding,
  onDecide,
  onOpenSource,
}: CorrelationTabProps) {
  const [data, setData] = useState<CorrelationOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);
  const [refsExpanded, setRefsExpanded] = useState(false);

  const loadCorrelation = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getCorrelation(caseId);
      setData(res);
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
              : "Failed to load contradictions and gaps.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    let active = true;
    getCorrelation(caseId)
      .then((res) => {
        if (!active) return;
        setData(res);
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
              err instanceof Error
                ? err.message
                : "Failed to load contradictions and gaps.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [caseId, refreshKey]);

  if (loading && !data) {
    return (
      <div className="flex min-h-[260px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
        <Spinner size="md" label="Loading contradictions, links, and gaps…" />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorBox
        title="Could not load analysis"
        message={error.message}
        code={error.code}
        status={error.status}
        onRetry={loadCorrelation}
      />
    );
  }

  const hasAny =
    data &&
    (data.contradictions.length > 0 ||
      data.links.length > 0 ||
      data.gaps.length > 0 ||
      data.covered_references.length > 0 ||
      data.excluded_references.length > 0);

  if (!data || !hasAny) {
    return (
      <EmptyState
        title={
          pipelineStatus === "not_run"
            ? "Correlation analysis not run yet"
            : "No contradictions, links, or gaps found"
        }
        description={
          pipelineStatus === "not_run"
            ? "Upload at least two evidence files and click Run analysis to detect contradictions, possible links, and missing evidence."
            : "Cross-file correlation completed with no contradictions, possible links, or gaps."
        }
        icon={<AlertTriangle className="h-5 w-5" aria-hidden="true" />}
      />
    );
  }

  const refCount =
    data.covered_references.length + data.excluded_references.length;

  return (
    <div className="space-y-6">
      {/* Summary Strip */}
      <section
        aria-label="Correlation summary counts"
        className="grid grid-cols-2 gap-3 lg:grid-cols-4"
      >
        <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
          <p className="text-xs font-medium text-[#A1A1AA]">Contradictions</p>
          <p
            className={`mt-1.5 text-2xl font-semibold tabular-nums ${
              data.contradictions.length > 0
                ? "text-[#FF6B76]"
                : "text-[#F4F4F6]"
            }`}
          >
            {data.contradictions.length}
          </p>
        </div>

        <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
          <p className="text-xs font-medium text-[#A1A1AA]">Possible links</p>
          <p className="mt-1.5 text-2xl font-semibold text-[#F5B942] tabular-nums">
            {data.links.length}
          </p>
        </div>

        <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
          <p className="text-xs font-medium text-[#A1A1AA]">Evidence gaps</p>
          <p className="mt-1.5 text-2xl font-semibold text-[#F4F4F6] tabular-nums">
            {data.gaps.length}
          </p>
        </div>

        <div className="rounded-2xl border border-[#24242C] bg-[#141419] p-4">
          <p className="text-xs font-medium text-[#A1A1AA]">
            Covered / Excluded refs
          </p>
          <p className="mt-1.5 text-2xl font-semibold text-[#F4F4F6] tabular-nums">
            {refCount}
          </p>
        </div>
      </section>

      {/* 1. CONTRADICTIONS */}
      <section aria-label="Contradictions" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#FF6B76]">
            Contradictions ({data.contradictions.length})
          </h2>
          <span className="text-xs text-[#71717A]">
            Conflicting claims placed side by side for officer verification
          </span>
        </div>

        {data.contradictions.length === 0 ? (
          <p className="rounded-2xl border border-[#24242C] bg-[#141419] px-5 py-4 text-xs text-[#A1A1AA]">
            No contradictions detected across the analysed files.
          </p>
        ) : (
          <div className="space-y-4">
            {data.contradictions.map((item) => (
              <article
                key={item.id}
                className="contradiction-wash rounded-2xl border border-[rgba(229,57,70,0.40)] p-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-[rgba(229,57,70,0.45)] bg-[rgba(229,57,70,0.18)] px-2.5 py-0.5 text-xs font-semibold text-[#FF6B76]">
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        Contradiction
                        {item.aspect ? ` · ${item.aspect}` : ""}
                      </span>
                    </span>
                    <KindBadge kind={item.kind} />
                    <CertaintyBadge
                      certainty={item.certainty ?? null}
                      confidence={item.confidence}
                    />
                    <StatusBadge
                      status={item.verification_status}
                      kind="verification"
                    />
                    <StatusBadge
                      status={item.officer_decision}
                      kind="decision"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={() => onSelectFinding(item.id)}
                    className="no-print inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                  >
                    <PanelRightOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Traceability</span>
                  </button>
                </div>

                <p className="devanagari-text mt-3 text-sm font-medium text-[#F4F4F6]">
                  {item.text}
                </p>

                {item.checks.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {item.checks.map((chk, idx) => (
                      <span
                        key={idx}
                        className="inline-flex items-center gap-1 rounded-md border border-[rgba(245,185,66,0.30)] bg-[rgba(245,185,66,0.10)] px-2 py-0.5 text-[11px] text-[#F5B942]"
                      >
                        <Info className="h-3 w-3 shrink-0" aria-hidden="true" />
                        {chk}
                      </span>
                    ))}
                  </div>
                )}

                {/* Side-by-side conflicting sources */}
                <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                  {item.citations.map((citation, idx) => (
                    <div
                      key={citation.id}
                      className="flex flex-col justify-between gap-3 rounded-xl border border-[#2E2E38] bg-[#141419]/95 p-4"
                    >
                      <div className="space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <SourceChip
                            filename={citation.filename}
                            fileType={citation.file_type}
                            location={citation.location}
                            onClick={() => onOpenSource(citation)}
                          />
                          <StatusBadge
                            status={citation.verification_status}
                            kind="verification"
                          />
                        </div>

                        {item.times[idx] && (
                          <p className="font-mono text-xs text-[#F5B942] tabular-nums">
                            Time: {item.times[idx]}
                          </p>
                        )}

                        {citation.claim && (
                          <p className="text-xs font-medium text-[#F4F4F6]">
                            {citation.claim}
                          </p>
                        )}

                        {citation.quoted_snippet && (
                          <blockquote className="devanagari-text rounded-lg border border-[#24242C] bg-[#0E0E12] px-3 py-2 text-xs text-[#F4F4F6]">
                            &ldquo;{citation.quoted_snippet}&rdquo;
                          </blockquote>
                        )}
                      </div>

                      <div className="flex items-center justify-between gap-2 pt-1">
                        {citation.verification_note ? (
                          <span className="truncate text-[11px] text-[#71717A]">
                            <ShieldCheck
                              className="mr-1 inline h-3 w-3"
                              aria-hidden="true"
                            />
                            {citation.verification_note}
                          </span>
                        ) : (
                          <span />
                        )}
                        <button
                          type="button"
                          onClick={() => onOpenSource(citation)}
                          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                        >
                          <ExternalLink
                            className="h-3 w-3"
                            aria-hidden="true"
                          />
                          <span>Open source</span>
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="no-print mt-4 border-t border-[#24242C] pt-3.5">
                  <DecisionButtons
                    decision={item.officer_decision}
                    onDecide={(payload) => onDecide(item.id, payload)}
                  />
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {/* 2. POSSIBLE LINKS */}
      <section aria-label="Possible links" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F5B942]">
            Possible Links ({data.links.length})
          </h2>
          <span className="text-xs text-[#71717A]">
            Cautious inferences for officer review — never automatic merges
          </span>
        </div>

        {data.links.length === 0 ? (
          <p className="rounded-2xl border border-[#24242C] bg-[#141419] px-5 py-4 text-xs text-[#A1A1AA]">
            No possible cross-file links proposed.
          </p>
        ) : (
          <div className="space-y-4">
            {data.links.map((link) => (
              <article
                key={link.id}
                className="rounded-2xl border border-[#24242C] bg-[#141419] p-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] px-2.5 py-0.5 text-xs font-medium text-[#F5B942]">
                      <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{linkTypeLabel(link.link_type)}</span>
                    </span>
                    <KindBadge kind={link.kind} />
                    <CertaintyBadge
                      certainty={link.certainty ?? null}
                      confidence={link.confidence}
                    />
                    <StatusBadge
                      status={link.verification_status}
                      kind="verification"
                    />
                    <StatusBadge
                      status={link.officer_decision}
                      kind="decision"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={() => onSelectFinding(link.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                  >
                    <PanelRightOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Traceability</span>
                  </button>
                </div>

                <p className="devanagari-text mt-3 text-sm font-medium text-[#F4F4F6]">
                  {link.text}
                </p>

                {link.items.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {link.items.map((it, idx) => (
                      <span
                        key={`${it}-${idx}`}
                        className="devanagari-text rounded-md border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 text-xs text-[#A1A1AA]"
                      >
                        {it}
                      </span>
                    ))}
                  </div>
                )}

                {/* Evidence For vs Against (Inconsistent points prominent) */}
                <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-xl border border-[rgba(34,197,94,0.28)] bg-[rgba(34,197,94,0.06)] p-3.5">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4ADE80]">
                      Consistent details ({link.consistent_points.length})
                    </h3>
                    {link.consistent_points.length === 0 ? (
                      <p className="mt-1.5 text-xs text-[#71717A]">
                        None noted.
                      </p>
                    ) : (
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-[#F4F4F6]">
                        {link.consistent_points.map((pt, i) => (
                          <li key={i} className="devanagari-text">
                            {pt}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="rounded-xl border border-[rgba(245,185,66,0.45)] bg-[rgba(245,185,66,0.10)] p-3.5">
                    <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#F5B942]">
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        Details against / gaps ({link.inconsistent_points.length})
                      </span>
                    </h3>
                    {link.inconsistent_points.length === 0 ? (
                      <p className="mt-1.5 text-xs text-[#A1A1AA]">
                        No conflicting details recorded.
                      </p>
                    ) : (
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs font-medium text-[#F4F4F6]">
                        {link.inconsistent_points.map((pt, i) => (
                          <li key={i} className="devanagari-text">
                            {pt}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Source citations */}
                {link.citations.length > 0 && (
                  <div className="mt-4 grid grid-cols-1 gap-2.5 md:grid-cols-2">
                    {link.citations.map((citation) => (
                      <div
                        key={citation.id}
                        className="flex flex-col justify-between gap-2 rounded-xl border border-[#24242C] bg-[#0E0E12] p-3"
                      >
                        <div className="space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <SourceChip
                              filename={citation.filename}
                              fileType={citation.file_type}
                              location={citation.location}
                              onClick={() => onOpenSource(citation)}
                            />
                            <StatusBadge
                              status={citation.verification_status}
                              kind="verification"
                            />
                          </div>
                          {citation.claim && (
                            <p className="text-xs text-[#A1A1AA]">
                              {citation.claim}
                            </p>
                          )}
                          {citation.quoted_snippet && (
                            <p className="devanagari-text text-xs text-[#F4F4F6]">
                              &ldquo;{citation.quoted_snippet}&rdquo;
                            </p>
                          )}
                        </div>
                        <div className="flex justify-end">
                          <button
                            type="button"
                            onClick={() => onOpenSource(citation)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                          >
                            <ExternalLink
                              className="h-3 w-3"
                              aria-hidden="true"
                            />
                            <span>Open source</span>
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <div className="no-print mt-4 border-t border-[#22222A] pt-3.5">
                  <DecisionButtons
                    decision={link.officer_decision}
                    onDecide={(payload) => onDecide(link.id, payload)}
                  />
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {/* 3. EVIDENCE GAPS */}
      <section aria-label="Evidence gaps" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
            Evidence Gaps ({data.gaps.length})
          </h2>
          <span className="text-xs text-[#71717A]">
            Referenced in sources but not yet uploaded to this case
          </span>
        </div>

        {data.gaps.length === 0 ? (
          <p className="rounded-2xl border border-[#24242C] bg-[#141419] px-5 py-4 text-xs text-[#A1A1AA]">
            No missing evidence gaps flagged.
          </p>
        ) : (
          <div className="space-y-3">
            {data.gaps.map((gap) => (
              <article
                key={gap.id}
                className="rounded-2xl border border-[#24242C] bg-[#141419] p-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-0.5 text-xs font-medium text-[#F4F4F6]">
                      <FileWarning
                        className="h-3.5 w-3.5 text-[#F5B942]"
                        aria-hidden="true"
                      />
                      <span>
                        Missing{" "}
                        {gap.evidence_kind.length > 0
                          ? gap.evidence_kind.join(", ")
                          : "evidence"}
                      </span>
                    </span>
                    <StatusBadge
                      status={gap.verification_status}
                      kind="verification"
                    />
                    <StatusBadge
                      status={gap.officer_decision}
                      kind="decision"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={() => onSelectFinding(gap.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                  >
                    <PanelRightOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Traceability</span>
                  </button>
                </div>

                <p className="devanagari-text mt-3 text-sm font-medium text-[#F4F4F6]">
                  {gap.text}
                </p>

                {gap.references.length > 0 && (
                  <ul className="mt-2.5 list-disc space-y-1 pl-5 text-xs text-[#A1A1AA]">
                    {gap.references.map((refStr, idx) => (
                      <li key={idx}>{refStr}</li>
                    ))}
                  </ul>
                )}

                {gap.citations.length > 0 && (
                  <div className="mt-3.5 grid grid-cols-1 gap-2.5 md:grid-cols-2">
                    {gap.citations.map((citation) => (
                      <div
                        key={citation.id}
                        className="flex flex-col justify-between gap-2 rounded-xl border border-[#24242C] bg-[#0E0E12] p-3"
                      >
                        <div className="space-y-1.5">
                          <SourceChip
                            filename={citation.filename}
                            fileType={citation.file_type}
                            location={citation.location}
                            onClick={() => onOpenSource(citation)}
                          />
                          {citation.quoted_snippet && (
                            <p className="devanagari-text text-xs text-[#F4F4F6]">
                              &ldquo;{citation.quoted_snippet}&rdquo;
                            </p>
                          )}
                        </div>
                        <div className="flex justify-end">
                          <button
                            type="button"
                            onClick={() => onOpenSource(citation)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                          >
                            <ExternalLink
                              className="h-3 w-3"
                              aria-hidden="true"
                            />
                            <span>Open source</span>
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <div className="no-print mt-4 border-t border-[#22222A] pt-3.5">
                  <DecisionButtons
                    decision={gap.officer_decision}
                    onDecide={(payload) => onDecide(gap.id, payload)}
                  />
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {/* 4. COVERED & EXCLUDED REFERENCES (Collapsible Secondary View) */}
      {refCount > 0 && (
        <section
          aria-label="Covered and excluded evidence references"
          className="rounded-2xl border border-[#24242C] bg-[#141419]"
        >
          <button
            type="button"
            aria-expanded={refsExpanded}
            onClick={() => setRefsExpanded((v) => !v)}
            className="flex w-full items-center justify-between px-5 py-3.5 text-left text-xs font-semibold uppercase tracking-wider text-[#A1A1AA] hover:text-[#F4F4F6]"
          >
            <span>
              Covered &amp; Excluded References ({refCount})
            </span>
            {refsExpanded ? (
              <ChevronUp className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          {refsExpanded && (
            <div className="grid grid-cols-1 gap-4 border-t border-[#22222A] p-5 md:grid-cols-2">
              <div className="space-y-2.5">
                <h3 className="text-xs font-semibold text-[#4ADE80]">
                  Already Uploaded ({data.covered_references.length})
                </h3>
                {data.covered_references.length === 0 ? (
                  <p className="text-xs text-[#71717A]">None.</p>
                ) : (
                  <ul className="space-y-2">
                    {data.covered_references.map((cov, idx) => (
                      <li
                        key={`${cov.reference}-${idx}`}
                        className="rounded-xl border border-[#24242C] bg-[#0E0E12] p-3 text-xs"
                      >
                        <div className="flex items-center gap-1.5 font-medium text-[#F4F4F6]">
                          <CheckCircle2
                            className="h-3.5 w-3.5 text-[#4ADE80]"
                            aria-hidden="true"
                          />
                          <span>{cov.description}</span>
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-[#A1A1AA]">
                          Matched: {cov.uploaded_file} · Source: {cov.source}
                        </p>
                        <p className="mt-1 text-[11px] text-[#71717A]">
                          {cov.reason}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-2.5">
                <h3 className="text-xs font-semibold text-[#A1A1AA]">
                  Excluded / Non-existent ({data.excluded_references.length})
                </h3>
                {data.excluded_references.length === 0 ? (
                  <p className="text-xs text-[#71717A]">None.</p>
                ) : (
                  <ul className="space-y-2">
                    {data.excluded_references.map((exc, idx) => (
                      <li
                        key={`${exc.file}-${idx}`}
                        className="rounded-xl border border-[#24242C] bg-[#0E0E12] p-3 text-xs"
                      >
                        <p className="font-medium text-[#F4F4F6]">
                          {exc.description}
                        </p>
                        <p className="mt-1 font-mono text-[11px] text-[#A1A1AA]">
                          {exc.file} ({exc.location})
                        </p>
                        <p className="mt-1 text-[11px] text-[#71717A]">
                          {exc.reason}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
