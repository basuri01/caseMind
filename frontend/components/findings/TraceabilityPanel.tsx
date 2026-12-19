"use client";

import { useEffect, useRef, useState } from "react";
import { ExternalLink, RefreshCw, ShieldCheck, Sparkles, X } from "lucide-react";
import type { CitationOut, DecisionIn, FindingOut } from "@/lib/api-types";
import { ApiError } from "@/lib/api";
import { formatIsoTimestamp, shortenId } from "@/lib/format";
import { CertaintyBadge } from "@/components/ui/CertaintyBadge";
import { DecisionButtons } from "@/components/ui/DecisionButtons";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { KindBadge } from "@/components/ui/KindBadge";
import { SourceChip } from "@/components/ui/SourceChip";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface TraceabilityPanelProps {
  open?: boolean;
  finding: FindingOut | null;
  loading?: boolean;
  error?: { message: string; code?: string; status?: number } | null;
  onRetryLoad?: () => void;
  onClose: () => void;
  onDecide?: (findingId: string, payload: DecisionIn) => Promise<void>;
  onVerify?: (findingId: string, media: boolean) => Promise<void>;
  onOpenSource?: (citation: CitationOut) => void;
  suppressEscape?: boolean;
  timezone?: string;
}

const FINDING_TYPE_LABEL: Record<FindingOut["finding_type"], string> = {
  event: "Event",
  entity: "Entity",
  contradiction: "Contradiction",
  gap: "Gap",
  link: "Possible link",
};

export function TraceabilityPanel({
  open,
  finding,
  loading = false,
  error = null,
  onRetryLoad,
  onClose,
  onDecide,
  onVerify,
  onOpenSource,
  suppressEscape = false,
  timezone,
}: TraceabilityPanelProps) {
  const isOpen = open ?? Boolean(finding);
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const [verifyingMode, setVerifyingMode] = useState<"text" | "media" | null>(
    null,
  );
  const [verifyError, setVerifyError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  // Manage open/close focus restoration cleanly
  useEffect(() => {
    if (!isOpen) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    closeButtonRef.current?.focus();

    return () => {
      previousFocusRef.current?.focus?.();
    };
  }, [isOpen]);

  // Escape key guard: only close TraceabilityPanel when no higher drawer (FileViewerDrawer) is open
  useEffect(() => {
    if (!isOpen) return;
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && !suppressEscape) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, suppressEscape, onClose]);

  if (!isOpen) return null;

  const isContradiction = finding?.finding_type === "contradiction";
  const failedCitations =
    finding?.citations.filter((c) => c.verification_status === "failed") ?? [];
  const hasMediaCitation =
    finding?.citations.some(
      (c) =>
        c.file_type === "image" ||
        c.file_type === "audio" ||
        c.file_type === "video",
    ) ?? false;

  async function handleVerify(media: boolean) {
    if (!finding || !onVerify || verifyingMode) return;
    setVerifyError(null);
    setVerifyingMode(media ? "media" : "text");
    try {
      await onVerify(finding.id, media);
    } catch (err) {
      if (err instanceof ApiError) {
        setVerifyError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setVerifyError({
          message:
            err instanceof Error
              ? err.message
              : "Could not re-verify citations.",
        });
      }
    } finally {
      setVerifyingMode(null);
    }
  }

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
        aria-labelledby="traceability-panel-title"
        className="relative z-10 flex h-full w-full max-w-[480px] flex-col border-l border-[#24242C] bg-[#141419] shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#22222A] px-5 py-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              {finding && (
                <>
                  <span className="rounded-md border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide text-[#A1A1AA]">
                    {FINDING_TYPE_LABEL[finding.finding_type]}
                  </span>
                  <span className="font-mono text-xs text-[#71717A] tabular-nums">
                    {shortenId(finding.id)}
                  </span>
                </>
              )}
            </div>
            <h2
              id="traceability-panel-title"
              className="text-base font-semibold text-[#F4F4F6]"
            >
              Traceability &amp; Verification
            </h2>
          </div>

          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close traceability panel"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {loading ? (
            <div className="flex min-h-[220px] items-center justify-center">
              <Spinner label="Loading finding traceability…" />
            </div>
          ) : error ? (
            <ErrorBox
              title="Could not load finding"
              message={error.message}
              code={error.code}
              status={error.status}
              onRetry={onRetryLoad}
            />
          ) : finding ? (
            <>
              {/* Finding summary */}
              <section
                aria-label="Finding summary"
                className={`rounded-xl border border-[#24242C] p-4 ${
                  isContradiction ? "contradiction-wash" : "bg-[#17171D]"
                }`}
              >
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <KindBadge kind={finding.kind} />
                  <CertaintyBadge
                    certainty={finding.certainty ?? null}
                    confidence={finding.confidence}
                  />
                  <StatusBadge
                    status={finding.verification_status}
                    kind="verification"
                  />
                </div>

                <p className="devanagari-text text-sm text-[#F4F4F6]">
                  {finding.text}
                </p>

                {finding.raw_time && (
                  <p className="mt-2.5 text-xs text-[#A1A1AA]">
                    Source time expression:{" "}
                    <span className="devanagari-text font-medium text-[#F4F4F6]">
                      {finding.raw_time}
                    </span>
                  </p>
                )}
              </section>

              {/* Overall verification alert if failed or unverified */}
              {finding.verification_status === "failed" && (
                <div
                  role="alert"
                  className="rounded-xl border border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.12)] px-3.5 py-3 text-xs text-[#FF6B76]"
                >
                  <p className="font-semibold">Citation verification failed</p>
                  <p className="mt-1 text-[#F4F4F6]">
                    {failedCitations[0]?.verification_note ||
                      "One or more cited snippets could not be matched verbatim at the cited location."}
                  </p>
                </div>
              )}

              {finding.verification_status === "unverified" && (
                <div className="rounded-xl border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.10)] px-3.5 py-3 text-xs text-[#F5B942]">
                  <p className="font-semibold">
                    Verification pending / unverified
                  </p>
                  <p className="mt-1 text-[#A1A1AA]">
                    Media or source citations have not been verified against the
                    original file yet. Inspect the source directly before
                    approving.
                  </p>
                </div>
              )}

              {/* On-demand re-verification controls */}
              {onVerify && finding.citations.length > 0 && (
                <div className="space-y-2 rounded-xl border border-[#24242C] bg-[#17171D] p-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#A1A1AA]">
                      Citation verification check
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={verifyingMode !== null}
                        onClick={() => handleVerify(false)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:opacity-60"
                      >
                        <RefreshCw
                          className={`h-3 w-3 ${
                            verifyingMode === "text" ? "animate-spin" : ""
                          }`}
                          aria-hidden="true"
                        />
                        <span>
                          {verifyingMode === "text"
                            ? "Checking…"
                            : "Re-verify text"}
                        </span>
                      </button>

                      {hasMediaCitation && (
                        <button
                          type="button"
                          disabled={verifyingMode !== null}
                          onClick={() => handleVerify(true)}
                          title="Re-checks cited audio/video/image files with Gemini (1 API call per media file)"
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.12)] px-2.5 py-1 text-xs font-medium text-[#F5B942] transition-colors hover:bg-[rgba(245,185,66,0.20)] disabled:opacity-60"
                        >
                          <Sparkles className="h-3 w-3" aria-hidden="true" />
                          <span>
                            {verifyingMode === "media"
                              ? "Checking media…"
                              : "Re-verify media (AI)"}
                          </span>
                        </button>
                      )}
                    </div>
                  </div>
                  {hasMediaCitation && (
                    <p className="text-[11px] text-[#71717A]">
                      Text check uses no AI quota. Media re-check sends 1 Gemini
                      request per cited audio, video, or image file.
                    </p>
                  )}
                  {verifyError && (
                    <ErrorBox
                      title="Verification request failed"
                      message={verifyError.message}
                      code={verifyError.code}
                      status={verifyError.status}
                    />
                  )}
                </div>
              )}

              {/* Citations */}
              <section aria-label="Source citations" className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                    Citations ({finding.citations.length})
                  </h3>
                </div>

                {finding.citations.length === 0 ? (
                  <p className="rounded-xl border border-[#24242C] bg-[#17171D] px-3.5 py-3 text-xs text-[#A1A1AA]">
                    No citations attached to this finding.
                  </p>
                ) : (
                  <ul className="space-y-3">
                    {finding.citations.map((citation) => (
                      <li
                        key={citation.id}
                        className="space-y-2.5 rounded-xl border border-[#24242C] bg-[#17171D] p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <SourceChip
                            filename={citation.filename}
                            fileType={citation.file_type}
                            location={citation.location}
                            onClick={
                              onOpenSource
                                ? () => onOpenSource(citation)
                                : undefined
                            }
                          />
                          <StatusBadge
                            status={citation.verification_status}
                            kind="verification"
                          />
                        </div>

                        {citation.claim && (
                          <p className="text-xs font-medium text-[#F4F4F6]">
                            {citation.claim}
                          </p>
                        )}

                        {citation.quoted_snippet ? (
                          <blockquote className="devanagari-text rounded-lg border border-[#24242C] bg-[#141419] px-3 py-2 text-xs text-[#F4F4F6]">
                            &ldquo;{citation.quoted_snippet}&rdquo;
                          </blockquote>
                        ) : (
                          <p className="text-xs italic text-[#71717A]">
                            Visual / media citation (no verbatim text snippet).
                          </p>
                        )}

                        {citation.verification_note && (
                          <p className="text-[11px] text-[#A1A1AA]">
                            <ShieldCheck
                              className="mr-1 inline h-3.5 w-3.5 text-[#71717A]"
                              aria-hidden="true"
                            />
                            {citation.verification_note}
                          </p>
                        )}

                        <div className="flex justify-end">
                          <button
                            type="button"
                            disabled={!onOpenSource}
                            onClick={() => onOpenSource?.(citation)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            <ExternalLink
                              className="h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                            <span>Open source</span>
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          ) : null}
        </div>

        {/* Officer Decision Footer */}
        {finding && (
          <div className="border-t border-[#22222A] bg-[#0E0E12] px-5 py-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                Officer Decision
              </span>
              <StatusBadge status={finding.officer_decision} kind="decision" />
            </div>

            {finding.decision && (
              <div className="mb-3 rounded-lg border border-[#24242C] bg-[#141419] px-3 py-2 text-xs text-[#A1A1AA]">
                <p className="tabular-nums">
                  Decided by{" "}
                  <span className="font-medium text-[#F4F4F6]">
                    {finding.decision.decided_by}
                  </span>{" "}
                  on {formatIsoTimestamp(finding.decision.decided_at, timezone)}
                </p>
                {finding.decision.note && (
                  <p className="devanagari-text mt-1 text-[#F4F4F6]">
                    Note: {finding.decision.note}
                  </p>
                )}
              </div>
            )}

            {onDecide ? (
              <DecisionButtons
                decision={finding.officer_decision}
                onDecide={(payload) => onDecide(finding.id, payload)}
              />
            ) : (
              <p className="text-xs text-[#71717A]">
                Decision controls become active inside the case workspace.
              </p>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
