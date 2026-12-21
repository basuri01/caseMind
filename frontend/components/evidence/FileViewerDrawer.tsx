"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Clock,
  Download,
  FileText,
  Image as ImageIcon,
  Languages,
  Maximize2,
  Minimize2,
  Video,
  Volume2,
  X,
} from "lucide-react";
import type {
  EvidenceFileOut,
  Locator,
  NumberedTextOut,
  TranscriptOut,
} from "@/lib/api-types";
import {
  ApiError,
  getFileContentUrl,
  getFileText,
  getFileTranscript,
  USE_FIXTURES,
} from "@/lib/api";
import { fileTypeLabel, formatBytes } from "@/lib/format";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { HashDisplay } from "@/components/ui/HashDisplay";
import { Spinner } from "@/components/ui/Spinner";

interface FileViewerDrawerProps {
  caseId: string;
  file: EvidenceFileOut | null;
  locator?: Locator | null;
  onClose: () => void;
}

function ViewerTypeIcon({ type }: { type: EvidenceFileOut["type"] }) {
  switch (type) {
    case "image":
      return <ImageIcon className="h-4 w-4 text-[#A1A1AA]" aria-hidden="true" />;
    case "audio":
      return <Volume2 className="h-4 w-4 text-[#A1A1AA]" aria-hidden="true" />;
    case "video":
      return <Video className="h-4 w-4 text-[#A1A1AA]" aria-hidden="true" />;
    default:
      return <FileText className="h-4 w-4 text-[#A1A1AA]" aria-hidden="true" />;
  }
}

function FixturesBinaryNotice({ label }: { label: string }) {
  return (
    <div
      role="note"
      className="rounded-xl border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.10)] px-4 py-3 text-xs text-[#F5B942]"
    >
      <p className="font-semibold">Fixtures mode — binary {label} unavailable</p>
      <p className="mt-1 text-[#A1A1AA]">
        Original file byte streaming (<span className="font-mono">/content</span>) requires the live FastAPI server (<span className="font-mono">NEXT_PUBLIC_USE_FIXTURES=false</span> on <span className="font-mono">:8000</span>).
      </p>
    </div>
  );
}

export function FileViewerDrawer({
  caseId,
  file,
  locator = null,
  onClose,
}: FileViewerDrawerProps) {
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const highlightedLineRef = useRef<HTMLDivElement | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const pendingSeekRef = useRef<number | null>(null);

  const [docViewMode, setDocViewMode] = useState<"text" | "pdf">("text");
  const [activePage, setActivePage] = useState(1);
  const [textData, setTextData] = useState<NumberedTextOut | null>(null);
  const [transcriptData, setTranscriptData] = useState<TranscriptOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [viewerError, setViewerError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [showTranslations, setShowTranslations] = useState(true);
  const [currentMediaTime, setCurrentMediaTime] = useState(0);
  const [actualImageSize, setActualImageSize] = useState(false);
  const [mediaMissingError, setMediaMissingError] = useState(false);

  const seekMediaElement = useCallback(
    (el: HTMLMediaElement | null, seconds: number) => {
      if (!el || !Number.isFinite(seconds) || seconds < 0) return;
      if (el.readyState >= 1) {
        el.currentTime = seconds;
        pendingSeekRef.current = null;
      } else {
        pendingSeekRef.current = seconds;
      }
    },
    [],
  );

  // Focus management & Escape handling
  useEffect(() => {
    if (!file) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      previousFocusRef.current?.focus?.();
    };
  }, [file, onClose]);

  // Fetch numbered text (documents) or transcript (audio) when file changes
  useEffect(() => {
    if (!file) return;
    let active = true;

    const targetPage =
      locator?.kind === "text" && locator.page ? locator.page : 1;
    const initialSeek =
      locator?.kind === "media" && locator.start_seconds != null
        ? locator.start_seconds
        : null;

    pendingSeekRef.current = initialSeek;

    // Reset state asynchronously inside microtask/effect flow cleanly
    Promise.resolve().then(() => {
      if (!active) return;
      setTextData(null);
      setTranscriptData(null);
      setViewerError(null);
      setActivePage(targetPage);
      setCurrentMediaTime(initialSeek ?? 0);
      setActualImageSize(false);
      setMediaMissingError(false);
      setDocViewMode("text");
    });

    if (file.type === "document") {
      Promise.resolve().then(() => {
        if (active) setLoading(true);
      });
      getFileText(caseId, file.id)
        .then((res) => {
          if (!active) return;
          setTextData(res);
          if (!res.has_text_layer || res.method === "pdf_scanned") {
            setDocViewMode("pdf");
          }
        })
        .catch((err) => {
          if (!active) return;
          if (err instanceof ApiError) {
            setViewerError({
              message: err.message,
              code: err.code,
              status: err.status || undefined,
            });
          } else {
            setViewerError({
              message:
                err instanceof Error ? err.message : "Unable to load text.",
            });
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    } else if (file.type === "audio") {
      Promise.resolve().then(() => {
        if (active) setLoading(true);
      });
      getFileTranscript(caseId, file.id)
        .then((res) => {
          if (!active) return;
          setTranscriptData(res);
        })
        .catch((err) => {
          if (!active) return;
          if (err instanceof ApiError) {
            setViewerError({
              message: err.message,
              code: err.code,
              status: err.status || undefined,
            });
          } else {
            setViewerError({
              message:
                err instanceof Error
                  ? err.message
                  : "Unable to load transcript.",
            });
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }

    return () => {
      active = false;
    };
  }, [caseId, file, locator]);

  // Apply seek immediately when locator changes on an already-loaded player
  useEffect(() => {
    if (!file || locator?.kind !== "media" || locator.start_seconds == null) {
      return;
    }
    const el = file.type === "audio" ? audioRef.current : videoRef.current;
    seekMediaElement(el, locator.start_seconds);
  }, [file, locator, seekMediaElement]);

  // Scroll highlighted cited line into view
  useEffect(() => {
    if (!textData || docViewMode !== "text") return;
    highlightedLineRef.current?.scrollIntoView({
      block: "center",
      behavior: "smooth",
    });
  }, [textData, docViewMode, activePage]);

  if (!file) return null;

  const isPdf = file.mime_type === "application/pdf";
  const contentUrl = getFileContentUrl(caseId, file.id, false);
  const downloadUrl = getFileContentUrl(caseId, file.id, true);

  const highlightPage =
    locator?.kind === "text" && locator.page ? locator.page : null;
  const highlightStart =
    locator?.kind === "text" && locator.line_start ? locator.line_start : null;
  const highlightEnd =
    locator?.kind === "text" && locator.line_end
      ? locator.line_end
      : highlightStart;

  function handleSegmentClick(seconds: number | null) {
    if (seconds === null) return;
    setCurrentMediaTime(seconds);
    if (!USE_FIXTURES && audioRef.current) {
      seekMediaElement(audioRef.current, seconds);
      audioRef.current.play().catch(() => {});
    }
  }

  return (
    <div className="no-print fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-black/70 backdrop-blur-[2px]"
        aria-hidden="true"
        onClick={onClose}
      />

      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="file-viewer-title"
        className="relative z-10 flex h-full w-full max-w-3xl flex-col border-l border-[#24242C] bg-[#141419] shadow-2xl"
      >
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#22222A] bg-[#0E0E12] px-5 py-4">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <ViewerTypeIcon type={file.type} />
              <h2
                id="file-viewer-title"
                className="truncate text-base font-semibold text-[#F4F4F6]"
              >
                {file.filename}
              </h2>
              <span className="rounded-md border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 text-[11px] font-medium text-[#A1A1AA]">
                {fileTypeLabel(file.type)}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 text-xs text-[#A1A1AA]">
              <span className="font-mono tabular-nums">
                {formatBytes(file.size_bytes)}
              </span>
              <span className="font-mono text-[#71717A]">{file.mime_type}</span>
              {file.clock_offset_seconds !== 0 && (
                <span className="inline-flex items-center gap-1 rounded-md border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.12)] px-2 py-0.5 font-mono text-[11px] text-[#F5B942] tabular-nums">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  Offset {file.clock_offset_seconds > 0 ? "+" : ""}
                  {file.clock_offset_seconds}s
                </span>
              )}
              <HashDisplay hash={file.sha256_hash} />
            </div>
          </div>

          <div className="flex items-center gap-2">
            {!USE_FIXTURES && (
              <a
                href={downloadUrl}
                download={file.filename}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Download</span>
              </a>
            )}
            <button
              ref={closeBtnRef}
              type="button"
              onClick={onClose}
              aria-label="Close file viewer"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6]"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Viewer Body */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {/* DOCUMENT VIEWER */}
          {file.type === "document" && (
            <div className="space-y-3">
              {isPdf && (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div
                    role="group"
                    aria-label="Document view mode"
                    className="inline-flex rounded-xl border border-[#24242C] bg-[#0E0E12] p-1"
                  >
                    <button
                      type="button"
                      aria-pressed={docViewMode === "text"}
                      onClick={() => setDocViewMode("text")}
                      className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                        docViewMode === "text"
                          ? "bg-[#1C1C23] text-[#F4F4F6]"
                          : "text-[#A1A1AA] hover:text-[#F4F4F6]"
                      }`}
                    >
                      Extracted numbered lines
                    </button>
                    <button
                      type="button"
                      aria-pressed={docViewMode === "pdf"}
                      onClick={() => setDocViewMode("pdf")}
                      className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                        docViewMode === "pdf"
                          ? "bg-[#1C1C23] text-[#F4F4F6]"
                          : "text-[#A1A1AA] hover:text-[#F4F4F6]"
                      }`}
                    >
                      Original PDF
                    </button>
                  </div>

                  {textData && (
                    <span className="font-mono text-[11px] text-[#71717A]">
                      Method: {textData.method}
                    </span>
                  )}
                </div>
              )}

              {docViewMode === "pdf" && isPdf ? (
                USE_FIXTURES ? (
                  <FixturesBinaryNotice label="PDF rendering" />
                ) : (
                  <div className="overflow-hidden rounded-xl border border-[#24242C] bg-[#0E0E12]">
                    <iframe
                      title={file.filename}
                      src={`${contentUrl}#page=${activePage}`}
                      className="h-[72vh] w-full"
                    />
                  </div>
                )
              ) : loading ? (
                <div className="flex min-h-[200px] items-center justify-center rounded-xl border border-[#24242C] bg-[#0E0E12]">
                  <Spinner label="Loading numbered text…" />
                </div>
              ) : viewerError ? (
                <ErrorBox
                  title={
                    viewerError.code === "not_available"
                      ? "Processed text not available yet"
                      : "Could not load document text"
                  }
                  message={
                    viewerError.code === "not_available"
                      ? `${viewerError.message} Run analysis first to extract numbered lines.`
                      : viewerError.message
                  }
                  code={viewerError.code}
                  status={viewerError.status}
                />
              ) : textData ? (
                <div className="space-y-3">
                  {textData.pages.length > 1 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {textData.pages.map((_, idx) => {
                        const pageNum = idx + 1;
                        return (
                          <button
                            key={pageNum}
                            type="button"
                            onClick={() => setActivePage(pageNum)}
                            className={`rounded-lg border px-2.5 py-1 font-mono text-xs tabular-nums ${
                              activePage === pageNum
                                ? "border-[#E53946] bg-[rgba(229,57,70,0.16)] text-[#F4F4F6]"
                                : "border-[#24242C] bg-[#1C1C23] text-[#A1A1AA] hover:text-[#F4F4F6]"
                            }`}
                          >
                            Page {pageNum}
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {!textData.has_text_layer && (
                    <div className="rounded-xl border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.10)] px-3.5 py-2.5 text-xs text-[#F5B942]">
                      Scanned PDF detected (no embedded text layer). Switch to Original PDF to inspect pages directly.
                    </div>
                  )}

                  <div className="overflow-hidden rounded-xl border border-[#24242C] bg-[#0E0E12]">
                    <div className="divide-y divide-[#181820] py-2">
                      {(textData.pages[activePage - 1] ?? []).map((line, i) => {
                        const lineNum = i + 1;
                        const isHighlighted =
                          highlightPage === activePage &&
                          highlightStart !== null &&
                          highlightEnd !== null &&
                          lineNum >= highlightStart &&
                          lineNum <= highlightEnd;

                        const isFirstHighlight =
                          isHighlighted && lineNum === highlightStart;

                        return (
                          <div
                            key={lineNum}
                            ref={
                              isFirstHighlight
                                ? highlightedLineRef
                                : undefined
                            }
                            className={`flex gap-3 px-4 py-1 text-sm ${
                              isHighlighted
                                ? "border-l-2 border-[#E53946] bg-[rgba(229,57,70,0.16)]"
                                : ""
                            }`}
                          >
                            <span className="w-8 shrink-0 select-none text-right font-mono text-xs text-[#71717A] tabular-nums">
                              {lineNum}
                            </span>
                            <span className="devanagari-text min-w-0 flex-1 whitespace-pre-wrap text-[#F4F4F6]">
                              {line || "\u00A0"}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              ) : null}
            </div>
          )}

          {/* IMAGE VIEWER */}
          {file.type === "image" && (
            <div className="space-y-3">
              {locator?.kind === "image" && locator.region && (
                <div className="inline-flex items-center gap-2 rounded-lg border border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.14)] px-3 py-1.5 text-xs text-[#FF6B76]">
                  <span>Cited region:</span>
                  <span className="font-semibold text-[#F4F4F6]">
                    {locator.region}
                  </span>
                </div>
              )}

              {USE_FIXTURES ? (
                <FixturesBinaryNotice label="image preview" />
              ) : mediaMissingError ? (
                <ErrorBox
                  title="Original file missing (410)"
                  code="file_missing"
                  status={410}
                  message="The stored original image could not be loaded from evidence storage."
                />
              ) : (
                <div className="space-y-2">
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={() => setActualImageSize((v) => !v)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
                    >
                      {actualImageSize ? (
                        <>
                          <Minimize2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Fit to frame</span>
                        </>
                      ) : (
                        <>
                          <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Actual size</span>
                        </>
                      )}
                    </button>
                  </div>
                  <div className="flex max-h-[72vh] items-center justify-center overflow-auto rounded-xl border border-[#24242C] bg-[#0E0E12] p-4">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={contentUrl}
                      alt={file.filename}
                      onError={() => setMediaMissingError(true)}
                      className={
                        actualImageSize
                          ? "max-w-none"
                          : "max-h-[66vh] max-w-full rounded-lg object-contain"
                      }
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          {/* AUDIO VIEWER + TRANSCRIPT */}
          {file.type === "audio" && (
            <div className="space-y-4">
              {USE_FIXTURES ? (
                <FixturesBinaryNotice label="audio playback" />
              ) : mediaMissingError ? (
                <ErrorBox
                  title="Original audio missing (410)"
                  code="file_missing"
                  status={410}
                  message="The stored original audio file could not be streamed from evidence storage."
                />
              ) : (
                <div className="rounded-xl border border-[#24242C] bg-[#0E0E12] p-4">
                  <audio
                    ref={audioRef}
                    controls
                    preload="metadata"
                    src={contentUrl}
                    onError={() => setMediaMissingError(true)}
                    onLoadedMetadata={(e) => {
                      if (pendingSeekRef.current !== null) {
                        e.currentTarget.currentTime = pendingSeekRef.current;
                        pendingSeekRef.current = null;
                      }
                    }}
                    onTimeUpdate={(e) =>
                      setCurrentMediaTime(e.currentTarget.currentTime)
                    }
                    className="w-full"
                  />
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                    Timestamped Transcript
                  </h3>
                  {transcriptData?.language && (
                    <span className="rounded-md border border-[#24242C] bg-[#1C1C23] px-2 py-0.5 text-[11px] text-[#A1A1AA]">
                      {transcriptData.language}
                    </span>
                  )}
                </div>

                {transcriptData && (
                  <button
                    type="button"
                    aria-pressed={showTranslations}
                    onClick={() => setShowTranslations((v) => !v)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
                  >
                    <Languages className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>
                      {showTranslations
                        ? "Hide English translation"
                        : "Show English translation"}
                    </span>
                  </button>
                )}
              </div>

              {loading ? (
                <div className="flex min-h-[160px] items-center justify-center rounded-xl border border-[#24242C] bg-[#0E0E12]">
                  <Spinner label="Loading audio transcript…" />
                </div>
              ) : viewerError ? (
                <ErrorBox
                  title={
                    viewerError.code === "not_available"
                      ? "Transcript not available yet"
                      : "Could not load transcript"
                  }
                  message={
                    viewerError.code === "not_available"
                      ? `${viewerError.message} Run analysis first to generate the timestamped transcript.`
                      : viewerError.message
                  }
                  code={viewerError.code}
                  status={viewerError.status}
                />
              ) : transcriptData ? (
                <ul className="space-y-2.5">
                  {transcriptData.transcript.map((seg, idx) => {
                    const segStart = seg.start_seconds ?? 0;
                    const segEnd = seg.end_seconds ?? segStart;
                    const isPlayingSegment =
                      currentMediaTime >= segStart &&
                      currentMediaTime <= segEnd &&
                      currentMediaTime > 0;
                    const isCitedSegment =
                      locator?.kind === "media" &&
                      locator.start_seconds != null &&
                      seg.start_seconds != null &&
                      seg.end_seconds != null &&
                      locator.start_seconds <= seg.end_seconds &&
                      (locator.end_seconds ?? locator.start_seconds) >=
                        seg.start_seconds;

                    return (
                      <li
                        key={`${seg.start}-${idx}`}
                        className={`rounded-xl border p-3.5 transition-colors ${
                          isCitedSegment || isPlayingSegment
                            ? "border-[#E53946] bg-[rgba(229,57,70,0.12)]"
                            : "border-[#24242C] bg-[#0E0E12]"
                        }`}
                      >
                        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-[#F4F4F6]">
                            {seg.speaker}
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              handleSegmentClick(seg.start_seconds)
                            }
                            className="rounded-md border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 font-mono text-[11px] text-[#F4F4F6] tabular-nums hover:bg-[#24242D]"
                            title={
                              USE_FIXTURES
                                ? "Timestamp marker"
                                : "Jump audio to this segment"
                            }
                          >
                            {seg.start} – {seg.end}
                          </button>
                        </div>

                        <p className="devanagari-text text-sm text-[#F4F4F6]">
                          {seg.text}
                        </p>

                        {showTranslations && seg.text_en && (
                          <p className="mt-1.5 text-xs text-[#A1A1AA]">
                            {seg.text_en}
                          </p>
                        )}

                        {seg.values && seg.values.length > 0 && (
                          <div className="mt-2.5 flex flex-wrap gap-1.5">
                            {seg.values.map((val, vIdx) => (
                              <span
                                key={`${val.spoken}-${vIdx}`}
                                className="inline-flex items-center gap-1 rounded-md border border-[#24242C] bg-[#17171D] px-2 py-0.5 text-[11px] text-[#A1A1AA]"
                              >
                                <span className="devanagari-text text-[#F4F4F6]">
                                  {val.spoken}
                                </span>
                                {val.normalised && (
                                  <span className="font-mono text-[#71717A] tabular-nums">
                                    → {val.normalised} ({val.kind})
                                  </span>
                                )}
                              </span>
                            ))}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </div>
          )}

          {/* VIDEO VIEWER */}
          {file.type === "video" && (
            <div className="space-y-3">
              {locator?.kind === "media" && locator.start_seconds != null && (
                <div className="inline-flex items-center gap-2 rounded-lg border border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.14)] px-3 py-1.5 font-mono text-xs text-[#FF6B76] tabular-nums">
                  <span>Cited clip position:</span>
                  <span className="font-semibold text-[#F4F4F6]">
                    {locator.start_seconds}s
                    {locator.end_seconds != null
                      ? ` – ${locator.end_seconds}s`
                      : ""}
                  </span>
                </div>
              )}

              {USE_FIXTURES ? (
                <FixturesBinaryNotice label="video streaming" />
              ) : mediaMissingError ? (
                <ErrorBox
                  title="Original video missing (410)"
                  code="file_missing"
                  status={410}
                  message="The stored original video file could not be streamed from evidence storage."
                />
              ) : (
                <div className="overflow-hidden rounded-xl border border-[#24242C] bg-[#0E0E12]">
                  <video
                    ref={videoRef}
                    controls
                    preload="metadata"
                    src={contentUrl}
                    onError={() => setMediaMissingError(true)}
                    onLoadedMetadata={(e) => {
                      if (pendingSeekRef.current !== null) {
                        e.currentTarget.currentTime = pendingSeekRef.current;
                        pendingSeekRef.current = null;
                      }
                    }}
                    className="max-h-[68vh] w-full bg-black"
                  />
                </div>
              )}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
