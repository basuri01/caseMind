"use client";

import { useId, useMemo, useRef, useState, type DragEvent } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Image as ImageIcon,
  ShieldCheck,
  Upload,
  Video,
  Volume2,
  XCircle,
} from "lucide-react";
import type {
  EvidenceFileOut,
  IntegrityItem,
  IntegrityReport,
  PipelineStatus,
  StageOut,
} from "@/lib/api-types";
import {
  ApiError,
  setClockOffset,
  uploadFiles,
  USE_FIXTURES,
  verifyIntegrity,
} from "@/lib/api";
import {
  fileTypeLabel,
  formatBytes,
  formatIsoTimestamp,
  shortenHash,
} from "@/lib/format";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { HashDisplay } from "@/components/ui/HashDisplay";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface EvidenceTabProps {
  caseId: string;
  timezone: string;
  files: EvidenceFileOut[];
  pipelineStatusData: PipelineStatus | null;
  pipelineRunning: boolean;
  onFilesChanged: () => Promise<void>;
  onOpenViewer: (file: EvidenceFileOut) => void;
}

const SUPPORTED_ACCEPT =
  ".pdf,.txt,.md,.jpg,.jpeg,.png,.webp,.heic,.heif,.mp3,.wav,.m4a,.aac,.ogg,.flac,.aiff,.mp4,.mov,.avi,.mkv,.webm,.mpeg";

function FileTypeIcon({ type }: { type: EvidenceFileOut["type"] }) {
  switch (type) {
    case "image":
      return <ImageIcon className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "audio":
      return <Volume2 className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "video":
      return <Video className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    default:
      return <FileText className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
  }
}

function formatUploadError(err: ApiError): string {
  const details =
    err.details && typeof err.details === "object"
      ? (err.details as Record<string, unknown>)
      : null;

  if (err.status === 409 && err.code === "duplicate_file") {
    const existing = details?.existing_filename;
    if (typeof existing === "string" && existing) {
      return `Already uploaded as "${existing}". (${err.message})`;
    }
    return err.message;
  }

  if (err.status === 413 && err.code === "file_too_large") {
    const maxMb = details?.max_upload_mb;
    const filename = details?.filename;
    if (typeof maxMb === "number") {
      return `${typeof filename === "string" ? `${filename}: ` : ""}Too large (max ${maxMb} MB).`;
    }
    return err.message;
  }

  if (err.status === 415 && err.code === "unsupported_file_type") {
    return err.message;
  }

  if (err.status === 400 && err.code === "empty_file") {
    return `File is empty (0 bytes): ${err.message}`;
  }

  return err.message;
}

function StageLabel({
  stage,
  filenameMap,
}: {
  stage: StageOut;
  filenameMap: Map<string, string>;
}) {
  if (stage.stage === "extract") {
    const fname = stage.file_id ? filenameMap.get(stage.file_id) : null;
    return <span>Extract · {fname ?? "File"}</span>;
  }
  const names: Record<StageOut["stage"], string> = {
    extract: "Extract",
    entities: "Entity resolution",
    timeline: "Timeline builder",
    correlation: "Correlation & gaps",
    verification: "Citation verification",
  };
  return <span>{names[stage.stage]}</span>;
}

function IntegrityBadge({ item }: { item: IntegrityItem }) {
  if (item.status === "ok") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[rgba(34,197,94,0.30)] bg-[rgba(34,197,94,0.14)] px-2 py-0.5 text-[11px] font-medium text-[#4ADE80]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        ok
      </span>
    );
  }
  return (
    <span
      title={`Expected ${shortenHash(item.expected_sha256)}, actual ${
        item.actual_sha256 ? shortenHash(item.actual_sha256) : "missing"
      }`}
      className="inline-flex items-center gap-1 rounded-full border border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.16)] px-2 py-0.5 text-[11px] font-medium text-[#FF6B76]"
    >
      <XCircle className="h-3 w-3" aria-hidden="true" />
      {item.status}
    </span>
  );
}

export function EvidenceTab({
  caseId,
  timezone,
  files,
  pipelineStatusData,
  pipelineRunning,
  onFilesChanged,
  onOpenViewer,
}: EvidenceTabProps) {
  const fileInputId = useId();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [verifyingIntegrity, setVerifyingIntegrity] = useState(false);
  const [integrityReport, setIntegrityReport] =
    useState<IntegrityReport | null>(null);
  const [integrityError, setIntegrityError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [offsetDrafts, setOffsetDrafts] = useState<Record<string, string>>({});
  const [savingOffsetId, setSavingOffsetId] = useState<string | null>(null);
  const [savedOffsetId, setSavedOffsetId] = useState<string | null>(null);
  const [offsetError, setOffsetError] = useState<{
    fileId: string;
    message: string;
  } | null>(null);

  const [stagesExpanded, setStagesExpanded] = useState(true);

  // Merge live pipeline status file entries when available
  const displayedFiles = useMemo(() => {
    if (!pipelineStatusData?.files?.length) return files;
    const statusMap = new Map(pipelineStatusData.files.map((f) => [f.id, f]));
    return files.map((f) => statusMap.get(f.id) ?? f);
  }, [files, pipelineStatusData]);

  const filenameMap = useMemo(
    () => new Map(displayedFiles.map((f) => [f.id, f.filename])),
    [displayedFiles],
  );

  const integrityMap = useMemo(() => {
    if (!integrityReport) return new Map<string, IntegrityItem>();
    return new Map(integrityReport.files.map((item) => [item.file_id, item]));
  }, [integrityReport]);

  async function handleFileListUpload(fileList: FileList | null) {
    if (!fileList || fileList.length === 0 || uploading) return;
    const selected = Array.from(fileList);
    setUploading(true);
    setUploadError(null);
    setUploadSuccess(null);

    try {
      const uploaded = await uploadFiles(caseId, selected);
      setUploadSuccess(
        `Uploaded ${uploaded.length} file${uploaded.length === 1 ? "" : "s"} with SHA-256 verification.`,
      );
      await onFilesChanged();
    } catch (err) {
      if (err instanceof ApiError) {
        setUploadError({
          message: formatUploadError(err),
          code: err.code,
          status: err.status || undefined,
        });
        // Earlier files in a batch may already be saved on 409/413
        if (err.status === 409 || err.status === 413) {
          await onFilesChanged();
        }
      } else {
        setUploadError({
          message:
            err instanceof Error ? err.message : "Failed to upload files.",
        });
      }
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    handleFileListUpload(e.dataTransfer.files);
  }

  async function handleVerifyIntegrity() {
    if (verifyingIntegrity) return;
    setVerifyingIntegrity(true);
    setIntegrityError(null);
    try {
      const report = await verifyIntegrity(caseId);
      setIntegrityReport(report);
    } catch (err) {
      if (err instanceof ApiError) {
        setIntegrityError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setIntegrityError({
          message:
            err instanceof Error
              ? err.message
              : "Could not verify file integrity.",
        });
      }
    } finally {
      setVerifyingIntegrity(false);
    }
  }

  async function handleSaveOffset(file: EvidenceFileOut) {
    const raw =
      offsetDrafts[file.id] ?? String(file.clock_offset_seconds);
    const parsed = Number(raw);
    if (!Number.isInteger(parsed) || parsed < -604800 || parsed > 604800) {
      setOffsetError({
        fileId: file.id,
        message: "Enter an integer between -604800 and 604800 seconds.",
      });
      return;
    }

    setSavingOffsetId(file.id);
    setOffsetError(null);
    try {
      await setClockOffset(caseId, file.id, parsed);
      setOffsetDrafts((prev) => {
        const next = { ...prev };
        delete next[file.id];
        return next;
      });
      setSavedOffsetId(file.id);
      setTimeout(() => {
        setSavedOffsetId((curr) => (curr === file.id ? null : curr));
      }, 2000);
      await onFilesChanged();
    } catch (err) {
      setOffsetError({
        fileId: file.id,
        message:
          err instanceof Error ? err.message : "Failed to save clock offset.",
      });
    } finally {
      setSavingOffsetId(null);
    }
  }

  const hasStages = Boolean(
    pipelineStatusData && pipelineStatusData.stages.length > 0,
  );
  const showStagePanel =
    hasStages &&
    (pipelineRunning ||
      pipelineStatusData?.status === "done_with_errors" ||
      pipelineStatusData?.status === "failed" ||
      stagesExpanded);

  return (
    <div className="space-y-5">
      {/* Top Row: Upload Dropzone & Integrity Card */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`flex flex-col justify-between rounded-2xl border border-dashed p-5 transition-colors lg:col-span-2 ${
            dragging
              ? "border-[#E53946] bg-[rgba(229,57,70,0.08)]"
              : "border-[#2E2E38] bg-[#141419]"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#2E2E38] bg-[#1C1C23] text-[#F4F4F6]">
                <Upload className="h-5 w-5" aria-hidden="true" />
              </div>
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-[#F4F4F6]">
                  Upload evidence files
                </h2>
                <p className="text-xs text-[#A1A1AA]">
                  Drag and drop documents, photos, call recordings, or CCTV clips. Originals are SHA-256 hashed and stored read-only.
                </p>
                {USE_FIXTURES && (
                  <p className="text-[11px] text-[#F5B942]">
                    Fixtures mode active: uploads require the live backend server (:8000).
                  </p>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                id={fileInputId}
                type="file"
                multiple
                accept={SUPPORTED_ACCEPT}
                onChange={(e) => handleFileListUpload(e.target.files)}
                className="visually-hidden"
              />
              <label
                htmlFor={fileInputId}
                className={`inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3.5 py-2 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] ${
                  uploading ? "pointer-events-none opacity-60" : ""
                }`}
              >
                {uploading ? (
                  <Spinner size="sm" label="Uploading…" />
                ) : (
                  <>
                    <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Choose files</span>
                  </>
                )}
              </label>
            </div>
          </div>

          {uploadSuccess && (
            <p
              role="status"
              className="mt-3 rounded-lg border border-[rgba(34,197,94,0.30)] bg-[rgba(34,197,94,0.12)] px-3 py-2 text-xs text-[#4ADE80]"
            >
              {uploadSuccess}
            </p>
          )}

          {uploadError && (
            <ErrorBox
              className="mt-3"
              title="Upload rejected"
              message={uploadError.message}
              code={uploadError.code}
              status={uploadError.status}
            />
          )}
        </div>

        {/* Integrity Verification Card */}
        <div className="flex flex-col justify-between rounded-2xl border border-[#24242C] bg-[#141419] p-5">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[#F4F4F6]">
                Evidence Integrity
              </h2>
              <ShieldCheck
                className="h-4 w-4 text-[#A1A1AA]"
                aria-hidden="true"
              />
            </div>
            <p className="text-xs text-[#A1A1AA]">
              Re-hash every stored original and verify against its upload SHA-256 digest (BSA §63(4)).
            </p>
          </div>

          <div className="mt-4 space-y-2.5">
            <button
              type="button"
              disabled={verifyingIntegrity || displayedFiles.length === 0}
              onClick={handleVerifyIntegrity}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3.5 py-2 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {verifyingIntegrity ? (
                <Spinner size="sm" label="Verifying SHA-256…" />
              ) : (
                <>
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Verify integrity</span>
                </>
              )}
            </button>

            {integrityReport && (
              <div
                role="status"
                className={`rounded-xl border px-3 py-2 text-xs ${
                  integrityReport.all_ok
                    ? "border-[rgba(34,197,94,0.30)] bg-[rgba(34,197,94,0.12)] text-[#4ADE80]"
                    : "border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.14)] text-[#FF6B76]"
                }`}
              >
                <p className="font-semibold">
                  {integrityReport.all_ok
                    ? `All ${integrityReport.files.length} files intact`
                    : "Integrity mismatch or missing file detected"}
                </p>
                <p className="mt-0.5 text-[11px] text-[#A1A1AA] tabular-nums">
                  Checked {formatIsoTimestamp(integrityReport.checked_at, timezone)}
                </p>
              </div>
            )}

            {integrityError && (
              <ErrorBox
                title="Integrity check failed"
                message={integrityError.message}
                code={integrityError.code}
                status={integrityError.status}
              />
            )}
          </div>
        </div>
      </div>

      {/* Pipeline Stages Progress */}
      {hasStages && pipelineStatusData && (
        <section
          aria-label="Pipeline stage progress"
          className={`rounded-2xl border border-[#24242C] p-4 ${
            pipelineStatusData.status === "failed"
              ? "contradiction-wash"
              : "bg-[#141419]"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <h2 className="text-sm font-semibold text-[#F4F4F6]">
                Pipeline Progress
              </h2>
              <StatusBadge
                status={pipelineStatusData.status}
                kind="pipeline"
              />
              {pipelineRunning && (
                <span className="font-mono text-[11px] text-[#A1A1AA]">
                  Polling every 2 s…
                </span>
              )}
            </div>

            <button
              type="button"
              onClick={() => setStagesExpanded((v) => !v)}
              aria-expanded={Boolean(showStagePanel)}
              className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
            >
              <span>{showStagePanel ? "Hide stages" : "Show stages"}</span>
              {showStagePanel ? (
                <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </button>
          </div>

          {showStagePanel && (
            <ul className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
              {pipelineStatusData.stages.map((st) => (
                <li
                  key={st.id}
                  className={`rounded-xl border px-3 py-2.5 text-xs ${
                    st.status === "rate_limited"
                      ? "border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.08)]"
                      : st.status === "failed"
                        ? "border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.10)]"
                        : "border-[#24242C] bg-[#0E0E12]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium text-[#F4F4F6]">
                      <StageLabel stage={st} filenameMap={filenameMap} />
                    </span>
                    <StatusBadge status={st.status} kind="processing" />
                  </div>
                  {st.message && (
                    <p
                      className={`mt-1 text-[11px] ${
                        st.status === "rate_limited"
                          ? "text-[#F5B942]"
                          : "text-[#A1A1AA]"
                      }`}
                    >
                      {st.message}
                    </p>
                  )}
                  {st.error && (
                    <p className="mt-1 text-[11px] text-[#FF6B76]">
                      {st.error}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Evidence Files List */}
      {displayedFiles.length === 0 ? (
        <EmptyState
          title="No evidence files uploaded yet"
          description="Upload FIRs, witness statements, inspection reports, photos, call recordings, or CCTV clips above, then click Run analysis."
        />
      ) : (
        <div className="overflow-hidden rounded-2xl border border-[#24242C] bg-[#141419]">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <caption className="visually-hidden">
                Uploaded evidence files for this case
              </caption>
              <thead>
                <tr className="border-b border-[#22222A] bg-[#111116] text-[11px] font-semibold uppercase tracking-wider text-[#71717A]">
                  <th scope="col" className="px-5 py-3.5">
                    File
                  </th>
                  <th scope="col" className="px-4 py-3.5">
                    Type &amp; Size
                  </th>
                  <th scope="col" className="px-4 py-3.5">
                    SHA-256 &amp; Integrity
                  </th>
                  <th scope="col" className="px-4 py-3.5">
                    Processing Status
                  </th>
                  <th scope="col" className="px-5 py-3.5">
                    Clock Offset (s)
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#22222A] text-sm">
                {displayedFiles.map((file) => {
                  const integrityItem = integrityMap.get(file.id);
                  const draftValue =
                    offsetDrafts[file.id] ?? String(file.clock_offset_seconds);
                  const isDirty =
                    draftValue !== String(file.clock_offset_seconds);
                  const isSavingThis = savingOffsetId === file.id;

                  return (
                    <tr
                      key={file.id}
                      className="align-top transition-colors hover:bg-[#191920]"
                    >
                      <td className="px-5 py-4">
                        <button
                          type="button"
                          onClick={() => onOpenViewer(file)}
                          className="group inline-flex items-center gap-2 text-left font-medium text-[#F4F4F6] hover:text-white"
                        >
                          <FileTypeIcon type={file.type} />
                          <span className="underline-offset-4 group-hover:underline">
                            {file.filename}
                          </span>
                        </button>
                        <p className="mt-1 text-xs text-[#71717A] tabular-nums">
                          Uploaded {formatIsoTimestamp(file.uploaded_at, timezone)}
                        </p>
                      </td>

                      <td className="whitespace-nowrap px-4 py-4 text-xs text-[#A1A1AA]">
                        <p className="font-medium text-[#F4F4F6]">
                          {fileTypeLabel(file.type)}
                        </p>
                        <p className="mt-0.5 font-mono text-[11px] text-[#71717A] tabular-nums">
                          {formatBytes(file.size_bytes)} · {file.mime_type}
                        </p>
                      </td>

                      <td className="px-4 py-4">
                        <div className="flex flex-wrap items-center gap-2">
                          <HashDisplay hash={file.sha256_hash} />
                          {integrityItem && (
                            <IntegrityBadge item={integrityItem} />
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-4">
                        <div className="space-y-1">
                          <StatusBadge
                            status={file.processing_status}
                            kind="processing"
                          />
                          {file.status_message && (
                            <p
                              className={`text-xs ${
                                file.processing_status === "rate_limited"
                                  ? "text-[#F5B942]"
                                  : "text-[#A1A1AA]"
                              }`}
                            >
                              {file.processing_status === "rate_limited" && (
                                <AlertTriangle
                                  className="mr-1 inline h-3 w-3"
                                  aria-hidden="true"
                                />
                              )}
                              {file.status_message}
                            </p>
                          )}
                          {file.error_message && (
                            <p className="text-xs text-[#FF6B76]">
                              {file.error_message}
                            </p>
                          )}
                        </div>
                      </td>

                      <td className="px-5 py-4">
                        <div className="flex items-center gap-1.5">
                          <label
                            htmlFor={`clock-offset-${file.id}`}
                            className="visually-hidden"
                          >
                            Clock offset in seconds for {file.filename}
                          </label>
                          <input
                            id={`clock-offset-${file.id}`}
                            type="number"
                            min={-604800}
                            max={604800}
                            step={1}
                            value={draftValue}
                            onChange={(e) => {
                              setOffsetError(null);
                              setOffsetDrafts((prev) => ({
                                ...prev,
                                [file.id]: e.target.value,
                              }));
                            }}
                            className="w-24 rounded-lg border border-[#2E2E38] bg-[#17171D] px-2.5 py-1 font-mono text-xs text-[#F4F4F6] tabular-nums"
                          />
                          <button
                            type="button"
                            disabled={!isDirty || isSavingThis}
                            onClick={() => handleSaveOffset(file)}
                            className="rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D] disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            {isSavingThis ? "…" : "Save"}
                          </button>
                          {savedOffsetId === file.id && (
                            <span
                              role="status"
                              className="inline-flex items-center gap-0.5 text-[11px] text-[#4ADE80]"
                            >
                              <Check className="h-3 w-3" aria-hidden="true" />
                              Saved
                            </span>
                          )}
                        </div>
                        {offsetError?.fileId === file.id && (
                          <p role="alert" className="mt-1 text-[11px] text-[#FF6B76]">
                            {offsetError.message}
                          </p>
                        )}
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
  );
}
