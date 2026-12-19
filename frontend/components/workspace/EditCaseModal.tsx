"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Save, X } from "lucide-react";
import type { CaseOut, CaseUpdate, ValidationErrorDetail } from "@/lib/api-types";
import { ApiError, updateCase } from "@/lib/api";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { Spinner } from "@/components/ui/Spinner";

interface EditCaseModalProps {
  caseData: CaseOut;
  onClose: () => void;
  onUpdated: (updated: CaseOut) => void;
}

const TIMEZONE_PRESETS = [
  "Asia/Kolkata",
  "UTC",
  "Asia/Kathmandu",
  "Asia/Dhaka",
  "Asia/Colombo",
  "Asia/Dubai",
];

export function EditCaseModal({
  caseData,
  onClose,
  onUpdated,
}: EditCaseModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleInputRef = useRef<HTMLInputElement | null>(null);
  const datalistId = useId();

  const [title, setTitle] = useState(caseData.title);
  const [incidentDate, setIncidentDate] = useState(
    caseData.incident_date ?? "",
  );
  const [timezone, setTimezone] = useState(caseData.timezone);
  const [saving, setSaving] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!dialog.open) {
      dialog.showModal();
    }
    titleInputRef.current?.focus();
  }, []);

  // Fallback for browsers lacking <dialog closedby="any">
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if ("closedBy" in HTMLDialogElement.prototype) return;

    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return (
        e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom
      );
    };

    const onPointerDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onPointerUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) {
        dialog.close();
      }
      pressedOutside = false;
    };

    dialog.addEventListener("pointerdown", onPointerDown);
    dialog.addEventListener("pointerup", onPointerUp);
    return () => {
      dialog.removeEventListener("pointerdown", onPointerDown);
      dialog.removeEventListener("pointerup", onPointerUp);
    };
  }, []);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (saving) return;

    const nextErrors: Record<string, string> = {};
    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      nextErrors.title = "Case title is required.";
    } else if (trimmedTitle.length > 300) {
      nextErrors.title = "Case title must be 300 characters or fewer.";
    }

    const trimmedTz = timezone.trim();
    if (!trimmedTz) {
      nextErrors.timezone = "Timezone is required (e.g. Asia/Kolkata).";
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      if (nextErrors.title) titleInputRef.current?.focus();
      return;
    }

    setFieldErrors({});
    setSubmitError(null);
    setSaving(true);

    const payload: CaseUpdate = {
      title: trimmedTitle,
      incident_date: incidentDate ? incidentDate : null,
      timezone: trimmedTz,
    };

    try {
      const updated = await updateCase(caseData.id, payload);
      onUpdated(updated);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 422 && Array.isArray(err.details)) {
          const mapped: Record<string, string> = {};
          for (const item of err.details as ValidationErrorDetail[]) {
            const loc = item.location ?? "";
            const key = loc.replace(/^body\./, "");
            if (key && item.message) {
              mapped[key] = item.message;
            }
          }
          if (Object.keys(mapped).length > 0) {
            setFieldErrors(mapped);
            setSaving(false);
            return;
          }
        }
        setSubmitError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setSubmitError({
          message:
            err instanceof Error
              ? err.message
              : "Could not update case metadata.",
        });
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: "any" } as Record<string, string>)}
      aria-labelledby="edit-case-dialog-title"
      onClose={onClose}
      className="m-auto w-[calc(100%-2rem)] max-w-lg rounded-2xl border border-[#24242C] bg-[#141419] p-0 shadow-2xl"
    >
      <div className="flex items-center justify-between border-b border-[#22222A] px-6 py-4">
        <div>
          <h1
            id="edit-case-dialog-title"
            className="text-base font-semibold text-[#F4F4F6]"
          >
            Edit Case Metadata
          </h1>
          <p className="mt-0.5 text-xs text-[#A1A1AA]">
            Updating incident date or timezone immediately recomputes the case timeline.
          </p>
        </div>
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          aria-label="Close modal"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6]"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <form onSubmit={handleSubmit} noValidate className="space-y-5 px-6 py-5">
        {submitError && (
          <ErrorBox
            title="Could not update case"
            message={submitError.message}
            code={submitError.code}
            status={submitError.status}
          />
        )}

        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <label
              htmlFor="edit-case-title"
              className="text-sm font-medium text-[#F4F4F6]"
            >
              Case title <span className="text-[#E53946]" aria-hidden="true">*</span>
            </label>
            <span className="font-mono text-[11px] text-[#71717A] tabular-nums">
              {title.length}/300
            </span>
          </div>
          <input
            ref={titleInputRef}
            id="edit-case-title"
            name="title"
            type="text"
            required
            maxLength={300}
            value={title}
            onChange={(e) => {
              setTitle(e.target.value);
              if (fieldErrors.title) {
                setFieldErrors((prev) => {
                  const next = { ...prev };
                  delete next.title;
                  return next;
                });
              }
            }}
            aria-invalid={Boolean(fieldErrors.title)}
            aria-describedby={fieldErrors.title ? "edit-title-err" : undefined}
            className="w-full rounded-xl border border-[#2E2E38] bg-[#17171D] px-3.5 py-2.5 text-sm text-[#F4F4F6] focus:border-[#E53946]"
          />
          {fieldErrors.title && (
            <p id="edit-title-err" role="alert" className="text-xs text-[#FF6B76]">
              {fieldErrors.title}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label
              htmlFor="edit-case-incident-date"
              className="text-sm font-medium text-[#F4F4F6]"
            >
              Incident date
            </label>
            <input
              id="edit-case-incident-date"
              name="incident_date"
              type="date"
              value={incidentDate}
              onChange={(e) => setIncidentDate(e.target.value)}
              aria-invalid={Boolean(fieldErrors.incident_date)}
              aria-describedby={
                fieldErrors.incident_date ? "edit-date-err" : "edit-date-help"
              }
              className="w-full rounded-xl border border-[#2E2E38] bg-[#17171D] px-3.5 py-2.5 font-mono text-sm text-[#F4F4F6] tabular-nums"
            />
            {fieldErrors.incident_date ? (
              <p id="edit-date-err" role="alert" className="text-xs text-[#FF6B76]">
                {fieldErrors.incident_date}
              </p>
            ) : (
              <p id="edit-date-help" className="text-xs text-[#71717A]">
                Anchors date-less statements in the timeline.
              </p>
            )}
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="edit-case-timezone"
              className="text-sm font-medium text-[#F4F4F6]"
            >
              Timezone
            </label>
            <input
              id="edit-case-timezone"
              name="timezone"
              type="text"
              list={datalistId}
              value={timezone}
              onChange={(e) => {
                setTimezone(e.target.value);
                if (fieldErrors.timezone) {
                  setFieldErrors((prev) => {
                    const next = { ...prev };
                    delete next.timezone;
                    return next;
                  });
                }
              }}
              spellCheck={false}
              autoCapitalize="none"
              aria-invalid={Boolean(fieldErrors.timezone)}
              aria-describedby={
                fieldErrors.timezone ? "edit-tz-err" : undefined
              }
              className="w-full rounded-xl border border-[#2E2E38] bg-[#17171D] px-3.5 py-2.5 font-mono text-sm text-[#F4F4F6]"
            />
            <datalist id={datalistId}>
              {TIMEZONE_PRESETS.map((tz) => (
                <option key={tz} value={tz} />
              ))}
            </datalist>
            {fieldErrors.timezone && (
              <p id="edit-tz-err" role="alert" className="text-xs text-[#FF6B76]">
                {fieldErrors.timezone}
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-[#22222A] pt-4">
          <button
            type="button"
            disabled={saving}
            onClick={() => dialogRef.current?.close()}
            className="rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-4 py-2 text-sm font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-xl bg-[#E53946] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#D12E3B] disabled:opacity-60"
          >
            {saving ? (
              <Spinner size="sm" label="Saving…" className="text-white" />
            ) : (
              <>
                <Save className="h-4 w-4" aria-hidden="true" />
                <span>Save changes</span>
              </>
            )}
          </button>
        </div>
      </form>
    </dialog>
  );
}
