"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  AlertOctagon,
  AlertTriangle,
  ExternalLink,
  HelpCircle,
  MessageSquare,
  PanelRightOpen,
  Send,
} from "lucide-react";
import type {
  AskOut,
  ClaimCitation,
  PipelineStatusCode,
} from "@/lib/api-types";
import { ApiError, askQuestion, getAskHistory } from "@/lib/api";
import { formatIsoTimestamp, shortenId } from "@/lib/format";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { SourceChip } from "@/components/ui/SourceChip";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface AskTabProps {
  caseId: string;
  timezone: string;
  pipelineStatus?: PipelineStatusCode;
  onSelectFinding: (findingId: string) => void;
  onOpenCitation: (citation: ClaimCitation) => void;
  onGoToEvidence: () => void;
}

const STARTER_QUESTIONS = [
  "When was the motorcycle last seen parked?",
  "मोटरसाइकिल का नंबर क्या है?",
  "What is the rider's home address?",
  "Are there any contradictions in the statements?",
];

export function AskTab({
  caseId,
  timezone,
  pipelineStatus,
  onSelectFinding,
  onOpenCitation,
  onGoToEvidence,
}: AskTabProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const latestAnswerRef = useRef<HTMLElement | null>(null);

  const [history, setHistory] = useState<AskOut[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [historyError, setHistoryError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);
  const [scrollToLatestId, setScrollToLatestId] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    setHistoryError(null);
    try {
      const items = await getAskHistory(caseId);
      setHistory(items);
    } catch (err) {
      if (err instanceof ApiError) {
        setHistoryError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setHistoryError({
          message:
            err instanceof Error
              ? err.message
              : "Failed to load conversation history.",
        });
      }
    } finally {
      setLoadingHistory(false);
    }
  }, [caseId]);

  useEffect(() => {
    let active = true;
    getAskHistory(caseId)
      .then((items) => {
        if (!active) return;
        setHistory(items);
        setHistoryError(null);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setHistoryError({
            message: err.message,
            code: err.code,
            status: err.status || undefined,
          });
        } else {
          setHistoryError({
            message:
              err instanceof Error
                ? err.message
                : "Failed to load conversation history.",
          });
        }
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [caseId]);

  useEffect(() => {
    if (!scrollToLatestId) return;
    latestAnswerRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "nearest",
    });
  }, [scrollToLatestId, history]);

  async function submitQuestion() {
    const trimmed = question.trim();
    if (!trimmed || trimmed.length > 1000 || asking) return;

    setAsking(true);
    setAskError(null);
    try {
      const created = await askQuestion(caseId, trimmed);
      setHistory((prev) => [...prev, created]);
      setQuestion("");
      setScrollToLatestId(created.id);
    } catch (err) {
      if (err instanceof ApiError) {
        setAskError({
          message: err.message,
          code: err.code,
          status: err.status || undefined,
        });
      } else {
        setAskError({
          message:
            err instanceof Error ? err.message : "Failed to answer question.",
        });
      }
    } finally {
      setAsking(false);
    }
  }

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    submitQuestion();
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitQuestion();
    }
  }

  function handlePickStarter(text: string) {
    setQuestion(text);
    setAskError(null);
    textareaRef.current?.focus();
  }

  if (pipelineStatus === "not_run" && history.length === 0 && !loadingHistory) {
    return (
      <EmptyState
        title="Analysis required before asking questions"
        description="Run the evidence analysis pipeline first so CaseMind can answer using extracted findings and verified citations."
        icon={<MessageSquare className="h-5 w-5" aria-hidden="true" />}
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

  return (
    <div className="space-y-5">
      {/* Starter Questions & Composer */}
      <section
        aria-label="Ask a question about this case"
        className="rounded-2xl border border-[#24242C] bg-[#141419] p-5"
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-[#F4F4F6]">
              Ask CaseMind (Hindi or English)
            </h2>
            <p className="mt-0.5 text-xs text-[#A1A1AA]">
              Answers use only extracted case findings and original source texts, with clickable citations.
            </p>
          </div>
          <span className="font-mono text-[11px] text-[#71717A] tabular-nums">
            {question.length}/1000
          </span>
        </div>

        <div className="mb-3 flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[11px] font-medium text-[#71717A]">
            Suggested:
          </span>
          {STARTER_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              disabled={asking}
              onClick={() => handlePickStarter(q)}
              className="devanagari-text rounded-full border border-[#24242C] bg-[#1C1C23] px-3 py-1 text-xs text-[#A1A1AA] transition-colors hover:border-[#3A3A48] hover:bg-[#24242D] hover:text-[#F4F4F6] disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <label htmlFor="ask-question-input" className="visually-hidden">
            Ask a question about the case evidence
          </label>
          <textarea
            ref={textareaRef}
            id="ask-question-input"
            rows={2}
            maxLength={1000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={asking}
            placeholder="Ask about times, witnesses, vehicles, or contradictions in English or Hindi…"
            className="devanagari-text w-full resize-y rounded-xl border border-[#2E2E38] bg-[#17171D] px-3.5 py-2.5 text-sm text-[#F4F4F6] placeholder-[#71717A] focus:border-[#E53946] disabled:opacity-60"
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] text-[#71717A]">
              Press Enter to send · Shift+Enter for new line
            </span>
            <button
              type="submit"
              disabled={
                asking || !question.trim() || question.trim().length > 1000
              }
              className="inline-flex items-center gap-2 rounded-xl bg-[#E53946] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#D12E3B] disabled:cursor-not-allowed disabled:opacity-55"
            >
              {asking ? (
                <Spinner size="sm" label="Searching evidence…" className="text-white" />
              ) : (
                <>
                  <Send className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Send</span>
                </>
              )}
            </button>
          </div>
        </form>

        {askError && (
          <div className="mt-4 space-y-2">
            <ErrorBox
              title="Could not answer question"
              message={askError.message}
              code={askError.code}
              status={askError.status}
              onRetry={
                askError.code === "not_ready" ? onGoToEvidence : submitQuestion
              }
            />
          </div>
        )}
      </section>

      {/* Conversation Thread */}
      {loadingHistory ? (
        <div className="flex min-h-[180px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
          <Spinner size="md" label="Loading Ask history…" />
        </div>
      ) : historyError ? (
        <ErrorBox
          title="Could not load Ask history"
          message={historyError.message}
          code={historyError.code}
          status={historyError.status}
          onRetry={loadHistory}
        />
      ) : history.length === 0 ? (
        <EmptyState
          title="No questions asked yet"
          description="Select a suggested question above or ask your own question in Hindi or English."
          icon={<MessageSquare className="h-5 w-5" aria-hidden="true" />}
        />
      ) : (
        <div className="space-y-4">
          {history.map((item, index) => {
            const isLatest = index === history.length - 1;
            return (
              <article
                key={item.id}
                ref={isLatest ? latestAnswerRef : undefined}
                className={`rounded-2xl border bg-[#141419] p-5 ${
                  item.uncited
                    ? "contradiction-wash border-[rgba(229,57,70,0.45)]"
                    : "border-[#24242C]"
                }`}
              >
                {/* Question Header */}
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#22222A] pb-3">
                  <div className="space-y-1">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#71717A]">
                      Officer Question
                    </span>
                    <h3 className="devanagari-text text-sm font-semibold text-[#F4F4F6]">
                      {item.question}
                    </h3>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#71717A] tabular-nums">
                    {item.answerable === "no" && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-[#2E2E38] bg-[#1F1F27] px-2.5 py-0.5 font-medium text-[#A1A1AA]">
                        <HelpCircle className="h-3 w-3" aria-hidden="true" />
                        Not in the evidence
                      </span>
                    )}
                    {item.answerable === "partly" && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] px-2.5 py-0.5 font-medium text-[#F5B942]">
                        Partially answered
                      </span>
                    )}
                    {item.model && (
                      <span className="font-mono">{item.model}</span>
                    )}
                    <span>{formatIsoTimestamp(item.created_at, timezone)}</span>
                  </div>
                </div>

                {/* Uncited Answer Critical Warning */}
                {item.uncited && (
                  <div
                    role="alert"
                    className="mt-3 flex items-start gap-2.5 rounded-xl border border-[rgba(229,57,70,0.45)] bg-[rgba(229,57,70,0.16)] px-3.5 py-3 text-xs text-[#FF6B76]"
                  >
                    <AlertOctagon
                      className="mt-0.5 h-4 w-4 shrink-0"
                      aria-hidden="true"
                    />
                    <div>
                      <p className="font-semibold">
                        Uncited answer — verification required
                      </p>
                      <p className="mt-0.5 text-[#F4F4F6]">
                        This response is not backed by verified source citations. Do not treat it as an established fact.
                      </p>
                    </div>
                  </div>
                )}

                {/* Answer Body */}
                <p className="devanagari-text mt-3.5 whitespace-pre-wrap text-sm leading-relaxed text-[#F4F4F6]">
                  {item.answer}
                </p>

                {/* Warnings */}
                {item.warnings && item.warnings.length > 0 && (
                  <div className="mt-3.5 space-y-2">
                    {item.warnings.map((w, wIdx) => (
                      <div
                        key={wIdx}
                        role="alert"
                        className="flex items-start gap-2 rounded-xl border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.12)] px-3.5 py-2.5 text-xs text-[#F5B942]"
                      >
                        <AlertTriangle
                          className="mt-0.5 h-4 w-4 shrink-0"
                          aria-hidden="true"
                        />
                        <span className="devanagari-text text-[#F4F4F6]">{w}</span>
                      </div>
                    ))}
                  </div>
                )}

                {/* Conflicts */}
                {item.conflicts && item.conflicts.length > 0 && (
                  <div className="mt-3.5 space-y-2">
                    {item.conflicts.map((conf) => (
                      <div
                        key={conf.finding_id}
                        className="contradiction-wash flex flex-wrap items-start justify-between gap-3 rounded-xl border border-[rgba(229,57,70,0.40)] p-3.5 text-xs"
                      >
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-[#FF6B76]">
                              Recorded Contradiction
                            </span>
                            {!conf.both_sides_cited && (
                              <span className="rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] px-2 py-0.5 text-[10px] font-medium text-[#F5B942]">
                                Counter-evidence added automatically
                              </span>
                            )}
                          </div>
                          <p className="devanagari-text text-[#F4F4F6]">
                            {conf.text}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => onSelectFinding(conf.finding_id)}
                          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                        >
                          <PanelRightOpen
                            className="h-3.5 w-3.5"
                            aria-hidden="true"
                          />
                          <span>Inspect contradiction</span>
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {/* Supporting Findings Pills */}
                {item.finding_ids && item.finding_ids.length > 0 && (
                  <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-medium text-[#71717A]">
                      Referenced findings:
                    </span>
                    {item.finding_ids.map((fid) => (
                      <button
                        key={fid}
                        type="button"
                        onClick={() => onSelectFinding(fid)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 font-mono text-[11px] text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
                      >
                        <PanelRightOpen className="h-3 w-3" aria-hidden="true" />
                        <span>{shortenId(fid)}</span>
                      </button>
                    ))}
                  </div>
                )}

                {/* Citations */}
                {item.citations && item.citations.length > 0 && (
                  <div className="mt-4 space-y-2 border-t border-[#22222A] pt-3.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[#A1A1AA]">
                      Source Citations ({item.citations.length})
                    </p>
                    <ul className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                      {item.citations.map((cit, cIdx) => (
                        <li
                          key={`${cit.id}-${cIdx}`}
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
                          </div>

                          <div className="flex items-center justify-between gap-2 pt-1">
                            {cit.finding_id ? (
                              <button
                                type="button"
                                onClick={() => onSelectFinding(cit.finding_id!)}
                                className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2 py-1 text-[11px] font-medium text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
                              >
                                <PanelRightOpen
                                  className="h-3 w-3"
                                  aria-hidden="true"
                                />
                                <span>Traceability</span>
                              </button>
                            ) : (
                              <span className="text-[11px] text-[#71717A]">
                                Direct source quote
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() => onOpenCitation(cit)}
                              className="inline-flex items-center gap-1 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-[11px] font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                            >
                              <ExternalLink
                                className="h-3 w-3"
                                aria-hidden="true"
                              />
                              <span>Open source</span>
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
