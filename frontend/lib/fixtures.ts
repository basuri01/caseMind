import type {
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
  RunStarted,
  SystemStatus,
  TimelineOut,
  TranscriptOut,
} from "./api-types";

import casesListJson from "../../docs/api/examples/cases_list.json";
import caseCreateJson from "../../docs/api/examples/case_create.json";
import caseAuditJson from "../../docs/api/examples/case_audit.json";
import correlationJson from "../../docs/api/examples/correlation.json";
import entitiesJson from "../../docs/api/examples/entities.json";
import fileTextJson from "../../docs/api/examples/file_text.json";
import fileTranscriptJson from "../../docs/api/examples/file_transcript.json";
import filesListJson from "../../docs/api/examples/files_list.json";
import findingGetJson from "../../docs/api/examples/finding_get.json";
import findingsListJson from "../../docs/api/examples/findings_list.json";
import graphJson from "../../docs/api/examples/graph.json";
import healthJson from "../../docs/api/examples/health.json";
import pipelineRunJson from "../../docs/api/examples/pipeline_run.json";
import pipelineStatusJson from "../../docs/api/examples/pipeline_status.json";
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

// In-memory session store seeded from docs/api/examples/ so fixtures mode
// supports interactive creation & officer decisions without mutating disk files.
let fixtureCases: CaseOut[] = clone(casesListJson as CaseOut[]);
const fixtureFindingsMap = new Map<string, FindingOut>(
  clone(findingsListJson as FindingOut[]).map((f) => [f.id, f]),
);
const seededFinding = clone(findingGetJson as FindingOut);
if (!fixtureFindingsMap.has(seededFinding.id)) {
  fixtureFindingsMap.set(seededFinding.id, seededFinding);
}

const fixtureFiles: EvidenceFileOut[] = clone(filesListJson as EvidenceFileOut[]);

export function makeFixtureNotFound(message: string) {
  return {
    status: 404,
    code: "not_found",
    message,
    details: null,
  };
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
    return clone(updated);
  },

  async getCaseAudit(caseId: string, limit = 500): Promise<AuditOut[]> {
    await this.getCase(caseId);
    const items = clone(caseAuditJson as AuditOut[]).filter(
      (entry) => entry.case_id === caseId || entry.case_id === null,
    );
    return items.slice(0, limit);
  },

  async listFiles(caseId: string): Promise<EvidenceFileOut[]> {
    const c = await this.getCase(caseId);
    if (c.file_count === 0) return [];
    return clone(fixtureFiles);
  },

  async getFile(caseId: string, fileId: string): Promise<EvidenceFileOut> {
    await this.getCase(caseId);
    const file = fixtureFiles.find((f) => f.id === fileId);
    if (!file) {
      throw makeFixtureNotFound(`File ${fileId} not found`);
    }
    return clone(file);
  },

  async getFileText(caseId: string, fileId: string): Promise<NumberedTextOut> {
    await this.getCase(caseId);
    const text = clone(fileTextJson as NumberedTextOut);
    if (text.file_id !== fileId) {
      const file = fixtureFiles.find((f) => f.id === fileId);
      if (!file) throw makeFixtureNotFound(`File ${fileId} not found`);
    }
    return text;
  },

  async getFileTranscript(caseId: string, fileId: string): Promise<TranscriptOut> {
    await this.getCase(caseId);
    const transcript = clone(fileTranscriptJson as TranscriptOut);
    if (transcript.file_id !== fileId) {
      const file = fixtureFiles.find((f) => f.id === fileId);
      if (!file) throw makeFixtureNotFound(`File ${fileId} not found`);
    }
    return transcript;
  },

  async setClockOffset(
    caseId: string,
    fileId: string,
    clockOffsetSeconds: number,
  ): Promise<EvidenceFileOut> {
    await this.getCase(caseId);
    const idx = fixtureFiles.findIndex((f) => f.id === fileId);
    if (idx === -1) {
      throw makeFixtureNotFound(`File ${fileId} not found`);
    }
    fixtureFiles[idx] = {
      ...fixtureFiles[idx],
      clock_offset_seconds: clockOffsetSeconds,
    };
    return clone(fixtureFiles[idx]);
  },

  async verifyIntegrity(caseId: string): Promise<IntegrityReport> {
    await this.getCase(caseId);
    return clone(verifyIntegrityJson as IntegrityReport);
  },

  async runPipeline(caseId: string, force = false): Promise<RunStarted> {
    await this.getCase(caseId);
    const run = clone(pipelineRunJson as RunStarted);
    return { ...run, case_id: caseId, force };
  },

  async getPipelineStatus(caseId: string): Promise<PipelineStatus> {
    const c = await this.getCase(caseId);
    const status = clone(pipelineStatusJson as PipelineStatus);
    if (c.pipeline_status === "not_run") {
      return {
        case_id: caseId,
        running: false,
        status: "not_run",
        run_id: null,
        stages: [],
        files: [],
      };
    }
    return status;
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
    return clone(updated);
  },

  async verifyFinding(caseId: string, findingId: string): Promise<FindingOut> {
    return this.getFinding(caseId, findingId);
  },

  async getTimeline(caseId: string, includeProcedural = false): Promise<TimelineOut> {
    await this.getCase(caseId);
    const source = includeProcedural ? timelineWithProceduralJson : timelineJson;
    return clone(source as TimelineOut);
  },

  async getCorrelation(caseId: string): Promise<CorrelationOut> {
    await this.getCase(caseId);
    return clone(correlationJson as CorrelationOut);
  },

  async getGraph(caseId: string): Promise<GraphOut> {
    await this.getCase(caseId);
    return clone(graphJson as GraphOut);
  },

  async listEntities(caseId: string): Promise<EntityGraph> {
    await this.getCase(caseId);
    return clone(entitiesJson as EntityGraph);
  },
};
