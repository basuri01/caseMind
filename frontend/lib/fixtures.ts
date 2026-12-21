import type {
  AskOut,
  AuditOut,
  CaseCreate,
  CaseOut,
  CaseUpdate,
  CorrelationOut,
  DecisionIn,
  EntityGraph,
  EvidenceFileOut,
  FindingOut,
  FindingType,
  GraphOut,
  Health,
  IntegrityReport,
  NumberedTextOut,
  PipelineStatus,
  ReportOut,
  RunStarted,
  SnapshotLoadIn,
  SnapshotLoadOut,
  SnapshotOut,
  SystemStatus,
  TimelineOut,
  TranscriptOut,
} from "./api-types";

import askAnswerEnJson from "../../docs/api/examples/ask_answer_en.json";
import askAnswerHiJson from "../../docs/api/examples/ask_answer_hi.json";
import askHistoryJson from "../../docs/api/examples/ask_history.json";
import askNotAnswerableJson from "../../docs/api/examples/ask_not_answerable.json";
import casesListJson from "../../docs/api/examples/cases_list.json";
import caseCreateJson from "../../docs/api/examples/case_create.json";
import caseAuditJson from "../../docs/api/examples/case_audit.json";
import correlationJson from "../../docs/api/examples/correlation.json";
import entitiesJson from "../../docs/api/examples/entities.json";
import error400WrongFileTypeJson from "../../docs/api/examples/error_400_wrong_file_type.json";
import error404NoReportJson from "../../docs/api/examples/error_404_no_report.json";
import error409NotReadyJson from "../../docs/api/examples/error_409_not_ready.json";
import error409PipelineRunningJson from "../../docs/api/examples/error_409_pipeline_running.json";
import fileTextJson from "../../docs/api/examples/file_text.json";
import fileTranscriptJson from "../../docs/api/examples/file_transcript.json";
import filesListJson from "../../docs/api/examples/files_list.json";
import findingGetJson from "../../docs/api/examples/finding_get.json";
import findingVerifyJson from "../../docs/api/examples/finding_verify.json";
import findingsListJson from "../../docs/api/examples/findings_list.json";
import graphJson from "../../docs/api/examples/graph.json";
import healthJson from "../../docs/api/examples/health.json";
import pipelineRunJson from "../../docs/api/examples/pipeline_run.json";
import pipelineStatusJson from "../../docs/api/examples/pipeline_status.json";
import pipelineStatusRunningJson from "../../docs/api/examples/pipeline_status_running.json";
import reportGenerateJson from "../../docs/api/examples/report_generate.json";
import reportJson from "../../docs/api/examples/report.json";
import snapshotLoadJson from "../../docs/api/examples/snapshot_load.json";
import snapshotsListJson from "../../docs/api/examples/snapshots_list.json";
import systemStatusJson from "../../docs/api/examples/system_status.json";
import timelineJson from "../../docs/api/examples/timeline.json";
import timelineWithProceduralJson from "../../docs/api/examples/timeline_with_procedural.json";
import verifyIntegrityJson from "../../docs/api/examples/verify_integrity.json";

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function makeHexId(): string {
  const bytes = new Uint8Array(16);
  if (typeof globalThis.crypto !== "undefined" && globalThis.crypto.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < 16; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

const SAMPLE_CASE_ID = "00000000000000000000000000000007";
const sampleBasedCaseIds = new Set<string>([SAMPLE_CASE_ID]);
const loadedSnapshotCaseIds = new Set<string>();

// In-memory session store seeded from docs/api/examples/ so fixtures mode
// supports interactive creation, clock offsets, simulated polling, decisions, report, ask, and snapshots.
let fixtureCases: CaseOut[] = clone(casesListJson as CaseOut[]);
const fixtureFindingsMap = new Map<string, FindingOut>(
  clone(findingsListJson as FindingOut[]).map((f) => [f.id, f]),
);
const seededFinding = clone(findingGetJson as FindingOut);
if (!fixtureFindingsMap.has(seededFinding.id)) {
  fixtureFindingsMap.set(seededFinding.id, seededFinding);
}

const fixtureFilesByCase = new Map<string, EvidenceFileOut[]>([
  [SAMPLE_CASE_ID, clone(filesListJson as EvidenceFileOut[])],
]);

const fixtureReportByCase = new Map<string, ReportOut>([
  [SAMPLE_CASE_ID, clone(reportJson as ReportOut)],
]);

const fixtureAskHistoryByCase = new Map<string, AskOut[]>([
  [SAMPLE_CASE_ID, clone(askHistoryJson as AskOut[])],
]);

// Tracks active simulated pipeline runs in fixtures mode (caseId -> remaining running polls)
const fixtureRunPollsRemaining = new Map<string, number>();

// In-memory audit log overlay per case so fixtures mode reflects new actions live
const fixtureAuditByCase = new Map<string, AuditOut[]>([
  [
    SAMPLE_CASE_ID,
    clone(caseAuditJson as AuditOut[]).filter(
      (entry) => entry.case_id === SAMPLE_CASE_ID,
    ),
  ],
]);
let nextAuditId = 1000;

function appendFixtureAudit(
  caseId: string,
  entry: Omit<AuditOut, "id" | "timestamp" | "case_id">,
) {
  const existing = fixtureAuditByCase.get(caseId) ?? [];
  const next: AuditOut = {
    id: nextAuditId++,
    timestamp: new Date().toISOString(),
    case_id: caseId,
    ...entry,
  };
  fixtureAuditByCase.set(caseId, [next, ...existing]);
}

export function makeFixtureNotFound(message: string) {
  return {
    status: 404,
    code: "not_found",
    message,
    details: null,
  };
}

function getCaseFiles(caseId: string): EvidenceFileOut[] {
  return fixtureFilesByCase.get(caseId) ?? [];
}

export const fixturesApi = {
  async getHealth(): Promise<Health> {
    return clone(healthJson as Health);
  },

  async getSystemStatus(): Promise<SystemStatus> {
    return clone(systemStatusJson as SystemStatus);
  },

  async listCases(): Promise<CaseOut[]> {
    return clone(fixtureCases);
  },

  async createCase(payload: CaseCreate): Promise<CaseOut> {
    const trimmed = payload.title.trim();
    if (!trimmed) {
      throw {
        status: 422,
        code: "validation_error",
        message: "body.title: String should have at least 1 character",
        details: [
          {
            location: "body.title",
            message: "String should have at least 1 character",
            type: "string_too_short",
          },
        ],
      };
    }
    if (trimmed.length > 300) {
      throw {
        status: 422,
        code: "validation_error",
        message: "body.title: String should have at most 300 characters",
        details: [
          {
            location: "body.title",
            message: "String should have at most 300 characters",
            type: "string_too_long",
          },
        ],
      };
    }

    const template = clone(caseCreateJson as CaseOut);
    const created: CaseOut = {
      ...template,
      id: makeHexId(),
      title: trimmed,
      incident_date: payload.incident_date ?? null,
      timezone: payload.timezone?.trim() || "Asia/Kolkata",
      created_at: new Date().toISOString(),
      file_count: 0,
      finding_count: 0,
      pipeline_status: "not_run",
    };
    fixtureCases = [created, ...fixtureCases];
    fixtureFilesByCase.set(created.id, []);
    fixtureAuditByCase.set(created.id, [
      {
        id: nextAuditId++,
        timestamp: created.created_at,
        case_id: created.id,
        actor: "officer",
        action: "create_case",
        target_type: "case",
        target_id: created.id,
        details: {
          title: created.title,
          incident_date: created.incident_date,
          timezone: created.timezone,
        },
      },
    ]);
    return clone(created);
  },

  async getCase(caseId: string): Promise<CaseOut> {
    const found = fixtureCases.find((c) => c.id === caseId);
    if (!found) {
      throw makeFixtureNotFound(`Case ${caseId} not found`);
    }
    return clone(found);
  },

  async updateCase(caseId: string, payload: CaseUpdate): Promise<CaseOut> {
    const idx = fixtureCases.findIndex((c) => c.id === caseId);
    if (idx === -1) {
      throw makeFixtureNotFound(`Case ${caseId} not found`);
    }
    const current = fixtureCases[idx];
    const updated: CaseOut = {
      ...current,
      title: payload.title !== undefined && payload.title !== null ? payload.title.trim() : current.title,
      incident_date: payload.incident_date !== undefined ? payload.incident_date : current.incident_date,
      timezone: payload.timezone !== undefined && payload.timezone !== null ? payload.timezone : current.timezone,
    };
    fixtureCases[idx] = updated;
    appendFixtureAudit(caseId, {
      actor: "officer",
      action: "update_case",
      target_type: "case",
      target_id: caseId,
      details: {
        incident_date: updated.incident_date,
        timezone: updated.timezone,
      },
    });
    return clone(updated);
  },

  async getCaseAudit(caseId: string, limit = 500): Promise<AuditOut[]> {
    await this.getCase(caseId);
    const items = fixtureAuditByCase.get(caseId) ?? [];
    return clone(items.slice(0, limit));
  },

  async listFiles(caseId: string): Promise<EvidenceFileOut[]> {
    await this.getCase(caseId);
    return clone(getCaseFiles(caseId));
  },

  async getFile(caseId: string, fileId: string): Promise<EvidenceFileOut> {
    await this.getCase(caseId);
    const file = getCaseFiles(caseId).find((f) => f.id === fileId);
    if (!file) {
      throw makeFixtureNotFound(`File ${fileId} not found`);
    }
    return clone(file);
  },

  async getFileText(caseId: string, fileId: string): Promise<NumberedTextOut> {
    const file = await this.getFile(caseId, fileId);
    if (file.type !== "document") {
      throw {
        status: 400,
        code: "wrong_file_type",
        message: "Extracted numbered text is only available for document files",
        details: null,
      };
    }
    const text = clone(fileTextJson as NumberedTextOut);
    if (file.id === text.file_id) {
      return text;
    }
    throw {
      status: 404,
      code: "not_available",
      message: `Fixtures mode includes extracted text only for ${text.filename}. Connect the live backend (:8000) to inspect text for ${file.filename}.`,
      details: null,
    };
  },

  async getFileTranscript(caseId: string, fileId: string): Promise<TranscriptOut> {
    const file = await this.getFile(caseId, fileId);
    if (file.type !== "audio") {
      throw clone(error400WrongFileTypeJson.error);
    }
    const transcript = clone(fileTranscriptJson as TranscriptOut);
    if (file.id === transcript.file_id) {
      return transcript;
    }
    throw {
      status: 404,
      code: "not_available",
      message: `Fixtures mode includes transcript data only for ${transcript.filename}. Connect the live backend (:8000) for ${file.filename}.`,
      details: null,
    };
  },

  async setClockOffset(
    caseId: string,
    fileId: string,
    clockOffsetSeconds: number,
  ): Promise<EvidenceFileOut> {
    await this.getCase(caseId);
    if (
      !Number.isInteger(clockOffsetSeconds) ||
      clockOffsetSeconds < -604800 ||
      clockOffsetSeconds > 604800
    ) {
      throw {
        status: 422,
        code: "validation_error",
        message: "body.clock_offset_seconds: Must be an integer between -604800 and 604800",
        details: [
          {
            location: "body.clock_offset_seconds",
            message: "Must be an integer between -604800 and 604800",
            type: "value_error",
          },
        ],
      };
    }
    const files = getCaseFiles(caseId);
    const idx = files.findIndex((f) => f.id === fileId);
    if (idx === -1) {
      throw makeFixtureNotFound(`File ${fileId} not found`);
    }
    const previousOffset = files[idx].clock_offset_seconds;
    files[idx] = {
      ...files[idx],
      clock_offset_seconds: clockOffsetSeconds,
    };
    fixtureFilesByCase.set(caseId, files);
    appendFixtureAudit(caseId, {
      actor: "officer",
      action: "clock_offset",
      target_type: "file",
      target_id: fileId,
      details: {
        filename: files[idx].filename,
        old_seconds: previousOffset,
        new_seconds: clockOffsetSeconds,
      },
    });
    return clone(files[idx]);
  },

  async verifyIntegrity(caseId: string): Promise<IntegrityReport> {
    await this.getCase(caseId);
    if (sampleBasedCaseIds.has(caseId)) {
      const rep = clone(verifyIntegrityJson as IntegrityReport);
      return { ...rep, case_id: caseId, checked_at: new Date().toISOString() };
    }
    const files = getCaseFiles(caseId);
    return {
      case_id: caseId,
      checked_at: new Date().toISOString(),
      all_ok: true,
      files: files.map((f) => ({
        file_id: f.id,
        filename: f.filename,
        expected_sha256: f.sha256_hash,
        actual_sha256: f.sha256_hash,
        status: "ok",
      })),
    };
  },

  async runPipeline(caseId: string, force = false): Promise<RunStarted> {
    const caseIdx = fixtureCases.findIndex((c) => c.id === caseId);
    if (caseIdx === -1) {
      throw makeFixtureNotFound(`Case ${caseId} not found`);
    }
    const remaining = fixtureRunPollsRemaining.get(caseId) ?? 0;
    if (remaining > 0) {
      throw clone(error409PipelineRunningJson.error);
    }

    fixtureRunPollsRemaining.set(caseId, 2);
    fixtureCases[caseIdx] = {
      ...fixtureCases[caseIdx],
      pipeline_status: "running",
    };

    const run = clone(pipelineRunJson as RunStarted);
    appendFixtureAudit(caseId, {
      actor: "officer",
      action: "pipeline_run",
      target_type: "case",
      target_id: caseId,
      details: {
        run_id: run.run_id,
        force,
      },
    });
    return { ...run, case_id: caseId, force };
  },

  async getPipelineStatus(caseId: string): Promise<PipelineStatus> {
    const caseIdx = fixtureCases.findIndex((c) => c.id === caseId);
    if (caseIdx === -1) {
      throw makeFixtureNotFound(`Case ${caseId} not found`);
    }
    const c = fixtureCases[caseIdx];
    const remaining = fixtureRunPollsRemaining.get(caseId) ?? 0;

    if (remaining > 0) {
      fixtureRunPollsRemaining.set(caseId, remaining - 1);
      const runningTemplate = clone(pipelineStatusRunningJson as PipelineStatus);
      const caseFiles = getCaseFiles(caseId);

      // Keep example rate-limited/queued showcase when sample files match, otherwise adapt cleanly
      if (caseId === SAMPLE_CASE_ID) {
        const filesWithLiveOffsets = caseFiles.map((f, index) => {
          if (index === 0) {
            return { ...f, processing_status: "queued" as const, status_message: null };
          }
          if (index === 5) {
            return {
              ...f,
              processing_status: "rate_limited" as const,
              status_message:
                "rate limited, retrying in 12 s (attempt 2 of 6, HTTP 429 RESOURCE_EXHAUSTED)",
            };
          }
          return { ...f, processing_status: "done" as const };
        });

        const stages = clone(pipelineStatusJson as PipelineStatus).stages.map((st) => {
          if (st.stage === "extract" && st.file_id === caseFiles[0]?.id) {
            return { ...st, status: "pending" as const, message: null };
          }
          if (st.stage === "extract" && st.file_id === caseFiles[5]?.id) {
            return {
              ...st,
              status: "rate_limited" as const,
              message:
                "rate limited, retrying in 12 s (attempt 2 of 6, HTTP 429 RESOURCE_EXHAUSTED)",
            };
          }
          if (st.stage !== "extract") {
            return { ...st, status: "pending" as const, message: null };
          }
          return st;
        });

        return {
          case_id: caseId,
          running: true,
          status: "running",
          run_id: runningTemplate.run_id,
          stages,
          files: filesWithLiveOffsets,
        };
      }

      return {
        ...runningTemplate,
        case_id: caseId,
        files: clone(caseFiles),
      };
    }

    if (fixtureRunPollsRemaining.has(caseId)) {
      fixtureRunPollsRemaining.delete(caseId);
      fixtureCases[caseIdx] = {
        ...fixtureCases[caseIdx],
        pipeline_status: caseId === SAMPLE_CASE_ID ? "done" : "done",
      };
    }

    if (c.pipeline_status === "not_run" && getCaseFiles(caseId).length === 0) {
      return {
        case_id: caseId,
        running: false,
        status: "not_run",
        run_id: null,
        stages: [],
        files: [],
      };
    }

    const doneTemplate = clone(pipelineStatusJson as PipelineStatus);
    return {
      ...doneTemplate,
      case_id: caseId,
      files: clone(getCaseFiles(caseId)),
    };
  },

  async listFindings(
    caseId: string,
    params?: { finding_type?: FindingType; include_procedural?: boolean },
  ): Promise<FindingOut[]> {
    const c = await this.getCase(caseId);
    if (c.finding_count === 0) return [];
    let items = clone(Array.from(fixtureFindingsMap.values()));
    if (params?.finding_type) {
      items = items.filter((f) => f.finding_type === params.finding_type);
    }
    if (params?.include_procedural === false) {
      items = items.filter((f) => !f.procedural);
    }
    return items;
  },

  async getFinding(caseId: string, findingId: string): Promise<FindingOut> {
    await this.getCase(caseId);
    const found = fixtureFindingsMap.get(findingId);
    if (!found) {
      throw makeFixtureNotFound(`Finding ${findingId} not found`);
    }
    return clone(found);
  },

  async decideFinding(
    caseId: string,
    findingId: string,
    payload: DecisionIn,
  ): Promise<FindingOut> {
    await this.getCase(caseId);
    const found = fixtureFindingsMap.get(findingId);
    if (!found) {
      throw makeFixtureNotFound(`Finding ${findingId} not found`);
    }
    const updated: FindingOut = {
      ...found,
      officer_decision: payload.decision,
      decision:
        payload.decision === "pending"
          ? null
          : {
              decided_by: "officer",
              decided_at: new Date().toISOString(),
              note: payload.note ?? null,
            },
    };
    fixtureFindingsMap.set(findingId, updated);
    appendFixtureAudit(caseId, {
      actor: "officer",
      action: "decision",
      target_type: "finding",
      target_id: findingId,
      details: {
        old: found.officer_decision,
        new: payload.decision,
        note: payload.note ?? null,
        finding_type: found.finding_type,
      },
    });
    return clone(updated);
  },

  async verifyFinding(
    caseId: string,
    findingId: string,
  ): Promise<FindingOut> {
    await this.getCase(caseId);
    const verifiedExample = clone(findingVerifyJson as FindingOut);
    if (findingId === verifiedExample.id) {
      const existing = fixtureFindingsMap.get(findingId);
      const merged: FindingOut = existing
        ? {
            ...verifiedExample,
            officer_decision: existing.officer_decision,
            decision: existing.decision,
          }
        : verifiedExample;
      fixtureFindingsMap.set(findingId, merged);
      return clone(merged);
    }
    return this.getFinding(caseId, findingId);
  },

  async getTimeline(caseId: string, includeProcedural = false): Promise<TimelineOut> {
    const c = await this.getCase(caseId);
    if (!sampleBasedCaseIds.has(caseId)) {
      return {
        case_id: caseId,
        timezone: c.timezone,
        incident_date: c.incident_date,
        events: [],
        untimed: [],
        hidden_procedural: 0,
      };
    }
    const source = clone(
      (includeProcedural
        ? timelineWithProceduralJson
        : timelineJson) as TimelineOut,
    );

    const applyFindingState = (ev: TimelineOut["events"][number]) => {
      const f = fixtureFindingsMap.get(ev.finding_id);
      if (!f) return ev;
      return {
        ...ev,
        officer_decision: f.officer_decision,
        verification_status: f.verification_status,
      };
    };

    return {
      ...source,
      case_id: caseId,
      timezone: c.timezone,
      incident_date: c.incident_date,
      events: source.events.map(applyFindingState),
      untimed: source.untimed.map(applyFindingState),
    };
  },

  async getCorrelation(caseId: string): Promise<CorrelationOut> {
    await this.getCase(caseId);
    if (!sampleBasedCaseIds.has(caseId)) {
      return {
        case_id: caseId,
        contradictions: [],
        gaps: [],
        links: [],
        covered_references: [],
        excluded_references: [],
      };
    }

    const data = clone(correlationJson as CorrelationOut);
    const syncItem = <T extends FindingOut>(item: T): T => {
      const f = fixtureFindingsMap.get(item.id);
      if (!f) return item;
      return {
        ...item,
        officer_decision: f.officer_decision,
        decision: f.decision,
        verification_status: f.verification_status,
        citations: f.citations,
      };
    };

    return {
      ...data,
      case_id: caseId,
      contradictions: data.contradictions.map(syncItem),
      gaps: data.gaps.map(syncItem),
      links: data.links.map(syncItem),
    };
  },

  async getGraph(caseId: string): Promise<GraphOut> {
    await this.getCase(caseId);
    if (!sampleBasedCaseIds.has(caseId)) {
      return {
        case_id: caseId,
        nodes: [],
        edges: [],
      };
    }

    const graph = clone(graphJson as GraphOut);
    return {
      ...graph,
      case_id: caseId,
      edges: graph.edges.map((edge) => {
        if (!edge.finding_id) return edge;
        const f = fixtureFindingsMap.get(edge.finding_id);
        if (!f) return edge;
        return {
          ...edge,
          officer_decision: f.officer_decision,
        };
      }),
    };
  },

  async listEntities(caseId: string): Promise<EntityGraph> {
    await this.getCase(caseId);
    if (!sampleBasedCaseIds.has(caseId)) {
      return { entities: [], links: [] };
    }
    return clone(entitiesJson as EntityGraph);
  },

  async getReport(caseId: string): Promise<ReportOut> {
    const c = await this.getCase(caseId);
    if (c.pipeline_status === "not_run") {
      throw clone(error409NotReadyJson.error);
    }
    const existing = fixtureReportByCase.get(caseId);
    if (!existing) {
      throw clone(error404NoReportJson.error);
    }
    return clone(existing);
  },

  async generateReport(caseId: string, force = false): Promise<ReportOut> {
    const c = await this.getCase(caseId);
    if (c.pipeline_status === "not_run") {
      throw clone(error409NotReadyJson.error);
    }
    const template = clone(reportGenerateJson as ReportOut);
    const generated: ReportOut = {
      ...template,
      id: makeHexId(),
      case_id: caseId,
      case_title: c.title,
      incident_date: c.incident_date,
      timezone: c.timezone,
      created_at: new Date().toISOString(),
    };
    fixtureReportByCase.set(caseId, generated);
    appendFixtureAudit(caseId, {
      actor: "officer",
      action: "report_generate",
      target_type: "report",
      target_id: generated.id,
      details: { force, model: generated.model },
    });
    return clone(generated);
  },

  async getAskHistory(caseId: string): Promise<AskOut[]> {
    await this.getCase(caseId);
    return clone(fixtureAskHistoryByCase.get(caseId) ?? []);
  },

  async askQuestion(caseId: string, question: string): Promise<AskOut> {
    const c = await this.getCase(caseId);
    const trimmed = question.trim();
    if (!trimmed) {
      throw {
        status: 422,
        code: "validation_error",
        message: "body.question: String should have at least 1 character",
        details: [
          {
            location: "body.question",
            message: "String should have at least 1 character",
            type: "string_too_short",
          },
        ],
      };
    }
    if (c.pipeline_status === "not_run") {
      throw clone(error409NotReadyJson.error);
    }

    const hasDevanagari = /[\u0900-\u097F]/.test(trimmed);
    const looksUnanswerable =
      /shoe|address|home|father|mother|salary|shoes/i.test(trimmed);

    const template = clone(
      (hasDevanagari
        ? askAnswerHiJson
        : looksUnanswerable
          ? askNotAnswerableJson
          : askAnswerEnJson) as AskOut,
    );

    const answer: AskOut = {
      ...template,
      id: makeHexId(),
      case_id: caseId,
      created_at: new Date().toISOString(),
      question: trimmed,
    };

    const existing = fixtureAskHistoryByCase.get(caseId) ?? [];
    fixtureAskHistoryByCase.set(caseId, [...existing, answer]);
    appendFixtureAudit(caseId, {
      actor: "officer",
      action: "ask",
      target_type: "case",
      target_id: caseId,
      details: { answerable: answer.answerable, cited: answer.cited },
    });
    return clone(answer);
  },

  async listSnapshots(): Promise<SnapshotOut[]> {
    const list = clone(snapshotsListJson as SnapshotOut[]);
    return list.map((s) =>
      s.is_default
        ? { ...s, loaded_case_ids: Array.from(loadedSnapshotCaseIds) }
        : s,
    );
  },

  async loadSnapshot(
    payload?: Partial<SnapshotLoadIn>,
  ): Promise<SnapshotLoadOut> {
    const reset = payload?.reset ?? false;
    const requestedName = payload?.name ?? "market-road-demo";
    const snapshots = snapshotsListJson as SnapshotOut[];
    const match = snapshots.find((s) => s.name === requestedName);
    if (!match) {
      throw {
        status: 404,
        code: "not_found",
        message: `Snapshot '${requestedName}' not found`,
        details: null,
      };
    }

    const removedCaseIds: string[] = [];
    if (reset && loadedSnapshotCaseIds.size > 0) {
      for (const oldId of loadedSnapshotCaseIds) {
        removedCaseIds.push(oldId);
        sampleBasedCaseIds.delete(oldId);
        fixtureFilesByCase.delete(oldId);
        fixtureReportByCase.delete(oldId);
        fixtureAskHistoryByCase.delete(oldId);
        fixtureAuditByCase.delete(oldId);
      }
      fixtureCases = fixtureCases.filter(
        (c) => !loadedSnapshotCaseIds.has(c.id),
      );
      loadedSnapshotCaseIds.clear();
    }

    const template = clone(snapshotLoadJson as SnapshotLoadOut);
    const newCaseId = makeHexId();
    const nowIso = new Date().toISOString();
    const loadedCase: CaseOut = {
      ...template.case,
      id: newCaseId,
      created_at: nowIso,
    };

    fixtureCases = [loadedCase, ...fixtureCases];
    sampleBasedCaseIds.add(newCaseId);
    loadedSnapshotCaseIds.add(newCaseId);
    fixtureFilesByCase.set(
      newCaseId,
      clone(filesListJson as EvidenceFileOut[]).map((f) => ({
        ...f,
        case_id: newCaseId,
      })),
    );
    fixtureReportByCase.set(newCaseId, {
      ...clone(reportJson as ReportOut),
      case_id: newCaseId,
    });
    fixtureAskHistoryByCase.set(
      newCaseId,
      clone(askHistoryJson as AskOut[]).map((a) => ({
        ...a,
        case_id: newCaseId,
      })),
    );
    fixtureAuditByCase.set(newCaseId, [
      {
        id: nextAuditId++,
        timestamp: nowIso,
        case_id: newCaseId,
        actor: "officer",
        action: "snapshot_import",
        target_type: "case",
        target_id: newCaseId,
        details: { snapshot: match.name, reset },
      },
      ...clone(caseAuditJson as AuditOut[])
        .filter((e) => e.case_id === SAMPLE_CASE_ID)
        .map((e) => ({ ...e, case_id: newCaseId })),
    ]);

    return {
      ...template,
      case: clone(loadedCase),
      snapshot: match.name,
      removed_case_ids: removedCaseIds,
      integrity: {
        ...template.integrity,
        case_id: newCaseId,
        checked_at: nowIso,
      },
    };
  },
};
