"use client";

import { useState } from "react";
import { Check, RotateCcw, X } from "lucide-react";
import type { DecisionIn, OfficerDecision } from "@/lib/api-types";

interface DecisionButtonsProps {
  decision: OfficerDecision;
  onDecide: (payload: DecisionIn) => Promise<void>;
  compact?: boolean;
  allowNote?: boolean;
  className?: string;
}

export function DecisionButtons({
  decision,
  onDecide,
  compact = false,
  allowNote = true,
  className = "",
}: DecisionButtonsProps) {
  const [pendingDecision, setPendingDecision] =
    useState<OfficerDecision | null>(null);
  const [note, setNote] = useState("");
  const [showNoteInput, setShowNoteInput] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const displayedDecision = pendingDecision ?? decision;

  async function handleSelect(next: OfficerDecision) {
    if (saving) return;
    setErrorMsg(null);
    setPendingDecision(next);
    setSaving(true);
    try {
      await onDecide({
        decision: next,
        note: note.trim() ? note.trim() : null,
      });
      if (next === "pending") {
        setNote("");
      }
      setShowNoteInput(false);
      setPendingDecision(null);
    } catch (err) {
      setPendingDecision(null);
      setErrorMsg(
        err instanceof Error ? err.message : "Could not save officer decision.",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className={`flex flex-col gap-2 ${className}`}>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={saving}
          aria-pressed={displayedDecision === "approved"}
          onClick={() => handleSelect("approved")}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-60 ${
            displayedDecision === "approved"
              ? "border-[rgba(34,197,94,0.45)] bg-[rgba(34,197,94,0.18)] text-[#4ADE80]"
              : "border-[#2E2E38] bg-[#1C1C23] text-[#F4F4F6] hover:bg-[#24242D]"
          }`}
        >
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{displayedDecision === "approved" ? "Approved" : "Approve"}</span>
        </button>

        <button
          type="button"
          disabled={saving}
          aria-pressed={displayedDecision === "rejected"}
          onClick={() => handleSelect("rejected")}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-60 ${
            displayedDecision === "rejected"
              ? "border-[rgba(229,57,70,0.50)] bg-[rgba(229,57,70,0.20)] text-[#FF6B76]"
              : "border-[#2E2E38] bg-[#1C1C23] text-[#F4F4F6] hover:bg-[#24242D]"
          }`}
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{displayedDecision === "rejected" ? "Rejected" : "Reject"}</span>
        </button>

        {displayedDecision !== "pending" && (
          <button
            type="button"
            disabled={saving}
            onClick={() => handleSelect("pending")}
            className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1.5 text-xs text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6] disabled:opacity-60"
            aria-label="Reset decision to in review"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            {!compact && <span>Reset</span>}
          </button>
        )}

        {allowNote && !compact && (
          <button
            type="button"
            onClick={() => setShowNoteInput((v) => !v)}
            className="ml-auto text-xs text-[#A1A1AA] underline-offset-4 hover:text-[#F4F4F6] hover:underline"
          >
            {showNoteInput ? "Hide note" : "Add note"}
          </button>
        )}
      </div>

      {allowNote && showNoteInput && (
        <div className="flex flex-col gap-1">
          <label htmlFor="officer-decision-note" className="text-xs text-[#A1A1AA]">
            Officer note (optional, audited)
          </label>
          <input
            id="officer-decision-note"
            type="text"
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Reason or verification note"
            className="w-full rounded-lg border border-[#2E2E38] bg-[#17171D] px-3 py-1.5 text-xs text-[#F4F4F6] placeholder-[#71717A]"
          />
        </div>
      )}

      {errorMsg && (
        <p role="alert" className="text-xs text-[#FF6B76]">
          {errorMsg}
        </p>
      )}
    </div>
  );
}
