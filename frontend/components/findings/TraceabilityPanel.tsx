"use client";

import { useEffect, useRef } from "react";
import { ExternalLink, ShieldCheck, X } from "lucide-react";
import type { CitationOut, DecisionIn, FindingOut } from "@/lib/api-types";
import { formatIsoTimestamp, shortenId } from "@/lib/format";
import { CertaintyBadge } from "@/components/ui/CertaintyBadge";
import { DecisionButtons } from "@/components/ui/DecisionButtons";
import { KindBadge } from "@/components/ui/KindBadge";
import { SourceChip } from "@/components/ui/SourceChip";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface TraceabilityPanelProps {
  finding: FindingOut | null;
  onClose: () => void;
  onDecide?: (findingId: string, payload: DecisionIn) => Promise<void>;
  onOpenSource?: (citation: CitationOut) => void;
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
  finding,
  onClose,
  onDecide,
  onOpenSource,
  timezone,
}: TraceabilityPanelProps) {
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!finding) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    closeButtonRef.current?.focus();

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      previousFocusRef.current?.focus?.();
    };
  }, [finding, onClose]);

  if (!finding) return null;

  const isContradiction = finding.finding_type === "contradiction";
  const failedCitations = finding.citations.filter(
    (c) => c.verification_status === "failed",
  );

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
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
              <span className="rounded-md border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide text-[#A1A1AA]">
                {FINDING_TYPE_LABEL[finding.finding_type]}
              </span>
              <span className="font-mono text-xs text-[#71717A] tabular-nums">
                {shortenId(finding.id)}
              </span>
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
                certainty={finding.certainty}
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
              <p className="font-semibold">Verification pending / unverified</p>
              <p className="mt-1 text-[#A1A1AA]">
                Media or source citations have not been verified against the original file yet. Inspect the source directly before approving.
              </p>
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
                        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Open source</span>
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        {/* Officer Decision Footer */}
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
      </aside>
    </div>
  );
}
