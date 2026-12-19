"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Clock,
  Filter,
  HelpCircle,
  MinusCircle,
  PanelRightOpen,
} from "lucide-react";
import type {
  EntityOut,
  EvidenceFileOut,
  PipelineStatusCode,
  TimelineEvent,
  TimelineOut,
} from "@/lib/api-types";
import { ApiError, getTimeline, listEntities } from "@/lib/api";
import { formatCaseLocalTime } from "@/lib/format";
import { CertaintyBadge } from "@/components/ui/CertaintyBadge";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { KindBadge } from "@/components/ui/KindBadge";
import { SourceChip } from "@/components/ui/SourceChip";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface TimelineTabProps {
  caseId: string;
  files: EvidenceFileOut[];
  pipelineStatus?: PipelineStatusCode;
  refreshKey: number;
  onSelectFinding: (findingId: string) => void;
  onOpenSourceEvent: (event: TimelineEvent) => void;
}

const ENTITY_TYPE_ORDER: Record<string, number> = {
  person: 0,
  vehicle: 1,
  phone: 2,
  place: 3,
  object: 4,
  organization: 5,
};

function entityTypeTag(type: string): string {
  switch (type) {
    case "person":
      return "Person";
    case "vehicle":
      return "Vehicle";
    case "phone":
      return "Phone";
    case "place":
      return "Place";
    case "object":
      return "Object";
    case "organization":
      return "Organization";
    default:
      return type;
  }
}

interface TimelineEventCardProps {
  event: TimelineEvent;
  untimed?: boolean;
  onSelectFinding: (findingId: string) => void;
  onOpenSourceEvent: (event: TimelineEvent) => void;
}

function TimelineEventCard({
  event,
  untimed = false,
  onSelectFinding,
  onOpenSourceEvent,
}: TimelineEventCardProps) {
  const { timeLabel, dateLabel } = formatCaseLocalTime(
    event.local_time,
    event.local_end,
    event.approximate,
  );

  return (
    <article
      className={`rounded-2xl border border-[#24242C] bg-[#141419] p-4 transition-colors hover:border-[#343440] ${
        event.verification_status === "failed" ? "contradiction-wash" : ""
      }`}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        {/* Time / Untimed Column */}
        <div className="shrink-0 sm:w-44 sm:border-r sm:border-[#22222A] sm:pr-4">
          {untimed ? (
            <div className="space-y-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#2E2E38] bg-[#1F1F27] px-2.5 py-0.5 text-xs font-medium text-[#A1A1AA]">
                <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Untimed</span>
              </span>
              {event.untimed_reason && (
                <p className="text-[11px] text-[#71717A]">
                  {event.untimed_reason}
                </p>
              )}
              {event.candidates && event.candidates.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 pt-0.5">
                  <span className="text-[10px] text-[#71717A]">Candidates:</span>
                  {event.candidates.map((cand) => (
                    <span
                      key={cand}
                      className="rounded border border-[#2E2E38] bg-[#1C1C23] px-1.5 py-0.5 font-mono text-[10px] text-[#F5B942] tabular-nums"
                    >
                      {cand}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-1">
              <p className="text-base font-semibold text-[#F4F4F6] tabular-nums">
                {timeLabel}
              </p>
              <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-[#71717A] tabular-nums">
                {dateLabel && <span>{dateLabel}</span>}
                {event.approximate && event.tolerance_minutes > 0 && (
                  <span>±{event.tolerance_minutes} min</span>
                )}
              </div>
              {event.meridiem_inferred && (
                <span
                  title={event.time_reason ?? "AM/PM inferred from context"}
                  className="mt-1 inline-flex items-center gap-1 rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] px-2 py-0.5 text-[10px] font-medium text-[#F5B942]"
                >
                  <AlertCircle className="h-3 w-3" aria-hidden="true" />
                  <span>AM/PM inferred</span>
                </span>
              )}
            </div>
          )}

          {event.raw_time && (
            <p className="devanagari-text mt-1.5 text-[11px] text-[#A1A1AA]">
              &ldquo;{event.raw_time}&rdquo;
            </p>
          )}
        </div>

        {/* Event Content + Metadata */}
        <div className="min-w-0 flex-1 space-y-3">
          <button
            type="button"
            onClick={() => onSelectFinding(event.finding_id)}
            className="group block w-full text-left"
          >
            <p className="devanagari-text text-sm font-medium text-[#F4F4F6] group-hover:text-white group-hover:underline">
              {event.text}
            </p>
            {event.quoted_snippet && (
              <p className="devanagari-text mt-1.5 line-clamp-2 border-l-2 border-[#2E2E38] pl-2.5 text-xs text-[#A1A1AA]">
                &ldquo;{event.quoted_snippet}&rdquo;
              </p>
            )}
            {event.meridiem_inferred && event.time_reason && (
              <p className="mt-1.5 text-[11px] text-[#71717A]">
                {event.time_reason}
              </p>
            )}
          </button>

          {/* Sibling interactive chips — no nested buttons */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
            <div className="flex flex-wrap items-center gap-2">
              {event.filename && (
                <SourceChip
                  filename={event.filename}
                  fileType={event.file_type}
                  location={event.location}
                  onClick={
                    event.file_id ? () => onOpenSourceEvent(event) : undefined
                  }
                />
              )}
              <KindBadge kind={event.kind} />
              <CertaintyBadge
                certainty={event.certainty ?? null}
                confidence={event.confidence}
              />
              <StatusBadge
                status={event.verification_status}
                kind="verification"
              />
              <StatusBadge
                status={event.officer_decision}
                kind="decision"
              />
              {event.polarity === "negative" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-[#2E2E38] bg-[#1F1F27] px-2.5 py-0.5 text-xs font-medium text-[#A1A1AA]">
                  <MinusCircle className="h-3 w-3" aria-hidden="true" />
                  <span>Negative</span>
                </span>
              )}
              {event.procedural && (
                <span className="rounded-full border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-0.5 text-[11px] text-[#71717A]">
                  Procedural
                </span>
              )}
            </div>

            <button
              type="button"
              onClick={() => onSelectFinding(event.finding_id)}
              className="no-print inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] transition-colors hover:bg-[#24242D]"
            >
              <PanelRightOpen className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Traceability</span>
            </button>
          </div>
        </div>
      </div>
    </article>
  );
}

export function TimelineTab({
  caseId,
  files,
  pipelineStatus,
  refreshKey,
  onSelectFinding,
  onOpenSourceEvent,
}: TimelineTabProps) {
  const [timeline, setTimeline] = useState<TimelineOut | null>(null);
  const [entities, setEntities] = useState<EntityOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const [includeProcedural, setIncludeProcedural] = useState(false);
  const [selectedFileId, setSelectedFileId] = useState<string>("all");
  const [selectedEntityId, setSelectedEntityId] = useState<string>("all");

  const fetchTimelineData = useCallback(
    async (procedural: boolean) => {
      setLoading(true);
      setError(null);
      try {
        const [tl, entityGraph] = await Promise.all([
          getTimeline(caseId, procedural),
          listEntities(caseId).catch(() => ({ entities: [], links: [] })),
        ]);
        setTimeline(tl);
        setEntities(entityGraph.entities);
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
                : "Failed to load case timeline.",
          });
        }
      } finally {
        setLoading(false);
      }
    },
    [caseId],
  );

  useEffect(() => {
    let active = true;

    Promise.all([
      getTimeline(caseId, includeProcedural),
      listEntities(caseId).catch(() => ({ entities: [], links: [] })),
    ])
      .then(([tl, entityGraph]) => {
        if (!active) return;
        setTimeline(tl);
        setEntities(entityGraph.entities);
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
                : "Failed to load case timeline.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [caseId, includeProcedural, refreshKey]);

  // Entities referenced by at least one timeline event, sorted with Person & Vehicle first
  const filterableEntities = useMemo(() => {
    if (!timeline) return [];
    const referencedIds = new Set<string>();
    for (const ev of [...timeline.events, ...timeline.untimed]) {
      for (const eid of ev.entity_ids) {
        referencedIds.add(eid);
      }
    }
    return entities
      .filter((e) => referencedIds.has(e.id))
      .sort((a, b) => {
        const orderA = ENTITY_TYPE_ORDER[a.entity_type] ?? 99;
        const orderB = ENTITY_TYPE_ORDER[b.entity_type] ?? 99;
        if (orderA !== orderB) return orderA - orderB;
        return a.name.localeCompare(b.name);
      });
  }, [timeline, entities]);

  const filterEvents = useCallback(
    (items: TimelineEvent[]) =>
      items.filter((ev) => {
        if (selectedFileId !== "all" && ev.file_id !== selectedFileId) {
          return false;
        }
        if (
          selectedEntityId !== "all" &&
          !ev.entity_ids.includes(selectedEntityId)
        ) {
          return false;
        }
        return true;
      }),
    [selectedFileId, selectedEntityId],
  );

  const filteredTimed = useMemo(
    () => (timeline ? filterEvents(timeline.events) : []),
    [timeline, filterEvents],
  );
  const filteredUntimed = useMemo(
    () => (timeline ? filterEvents(timeline.untimed) : []),
    [timeline, filterEvents],
  );

  const hasFilters = selectedFileId !== "all" || selectedEntityId !== "all";
  const totalTimed = timeline?.events.length ?? 0;
  const totalUntimed = timeline?.untimed.length ?? 0;

  if (loading && !timeline) {
    return (
      <div className="flex min-h-[240px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
        <Spinner size="md" label="Loading chronological timeline…" />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorBox
        title="Could not load timeline"
        message={error.message}
        code={error.code}
        status={error.status}
        onRetry={() => fetchTimelineData(includeProcedural)}
      />
    );
  }

  if (!timeline || (totalTimed === 0 && totalUntimed === 0)) {
    return (
      <EmptyState
        title={
          pipelineStatus === "not_run"
            ? "Timeline not generated yet"
            : "No timeline events extracted"
        }
        description={
          pipelineStatus === "not_run"
            ? "Upload evidence files and click Run analysis to extract events across documents, audio, and CCTV."
            : "No timed or untimed events were extracted for this case."
        }
        icon={<Clock className="h-5 w-5" aria-hidden="true" />}
      />
    );
  }

  return (
    <div className="space-y-5">
      {/* Filter & Controls Bar */}
      <section
        aria-label="Timeline filters"
        className="no-print flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#24242C] bg-[#141419] p-4"
      >
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#A1A1AA]">
            <Filter className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Filter</span>
          </span>

          <div className="flex items-center gap-2">
            <label
              htmlFor="timeline-file-filter"
              className="text-xs text-[#71717A]"
            >
              Source
            </label>
            <select
              id="timeline-file-filter"
              value={selectedFileId}
              onChange={(e) => setSelectedFileId(e.target.value)}
              className="h-8 rounded-lg border border-[#2E2E38] bg-[#17171D] px-2.5 text-xs text-[#F4F4F6]"
            >
              <option value="all">All files ({files.length})</option>
              {files.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.filename}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label
              htmlFor="timeline-entity-filter"
              className="text-xs text-[#71717A]"
            >
              Person / Vehicle
            </label>
            <select
              id="timeline-entity-filter"
              value={selectedEntityId}
              onChange={(e) => setSelectedEntityId(e.target.value)}
              className="h-8 max-w-[240px] rounded-lg border border-[#2E2E38] bg-[#17171D] px-2.5 text-xs text-[#F4F4F6]"
            >
              <option value="all">All entities</option>
              {filterableEntities.map((ent) => (
                <option key={ent.id} value={ent.id}>
                  [{entityTypeTag(ent.entity_type)}] {ent.name}
                </option>
              ))}
            </select>
          </div>

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-3 py-1.5 text-xs text-[#F4F4F6] hover:bg-[#24242D]">
            <input
              type="checkbox"
              checked={includeProcedural}
              onChange={(e) => {
                setLoading(true);
                setIncludeProcedural(e.target.checked);
              }}
              className="h-3.5 w-3.5 accent-[#E53946]"
            />
            <span>
              Show procedural events
              {!includeProcedural && timeline.hidden_procedural > 0
                ? ` (${timeline.hidden_procedural} hidden)`
                : ""}
            </span>
          </label>
        </div>

        <div className="flex items-center gap-3 text-xs text-[#71717A] tabular-nums">
          <span>
            {filteredTimed.length} timed · {filteredUntimed.length} untimed
          </span>
          {hasFilters && (
            <button
              type="button"
              onClick={() => {
                setSelectedFileId("all");
                setSelectedEntityId("all");
              }}
              className="rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
            >
              Clear
            </button>
          )}
        </div>
      </section>

      {filteredTimed.length === 0 && filteredUntimed.length === 0 ? (
        <EmptyState
          title="No events match current filters"
          description="Try clearing the source file or entity filter, or enable procedural events."
          action={
            <button
              type="button"
              onClick={() => {
                setSelectedFileId("all");
                setSelectedEntityId("all");
              }}
              className="rounded-xl border border-[#2E2E38] bg-[#1C1C23] px-3.5 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
            >
              Clear filters
            </button>
          }
        />
      ) : (
        <>
          {/* Chronological Timed Events */}
          <section aria-label="Timed chronological events" className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                Chronological Sequence ({filteredTimed.length})
              </h2>
              <span className="font-mono text-[11px] text-[#71717A]">
                Local timezone: {timeline.timezone}
                {timeline.incident_date
                  ? ` · Incident date ${timeline.incident_date}`
                  : ""}
              </span>
            </div>

            {filteredTimed.length === 0 ? (
              <p className="rounded-2xl border border-[#24242C] bg-[#141419] px-5 py-4 text-xs text-[#A1A1AA]">
                No timed events match the active filters.
              </p>
            ) : (
              <div className="relative space-y-3 pl-5 before:absolute before:bottom-3 before:left-[7px] before:top-3 before:w-px before:bg-[#24242C]">
                {filteredTimed.map((ev) => (
                  <div key={ev.finding_id} className="relative">
                    <span
                      aria-hidden="true"
                      className={`absolute -left-5 top-5 h-3.5 w-3.5 rounded-full border-2 border-[#0B0B0E] ${
                        ev.verification_status === "failed"
                          ? "bg-[#E53946]"
                          : ev.officer_decision === "approved"
                            ? "bg-[#22C55E]"
                            : "bg-[#A1A1AA]"
                      }`}
                    />
                    <TimelineEventCard
                      event={ev}
                      onSelectFinding={onSelectFinding}
                      onOpenSourceEvent={onOpenSourceEvent}
                    />
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Untimed Events */}
          {filteredUntimed.length > 0 && (
            <section aria-label="Untimed events" className="space-y-3 pt-2">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#A1A1AA]">
                  Untimed Events ({filteredUntimed.length})
                </h2>
                <span className="text-[11px] text-[#71717A]">
                  Observations without a resolved timestamp, in source order
                </span>
              </div>

              <div className="space-y-3">
                {filteredUntimed.map((ev) => (
                  <TimelineEventCard
                    key={ev.finding_id}
                    event={ev}
                    untimed
                    onSelectFinding={onSelectFinding}
                    onOpenSourceEvent={onOpenSourceEvent}
                  />
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
