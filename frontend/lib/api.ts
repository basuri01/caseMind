import type {
  AskOut,
  AuditOut,
  CaseCreate,
  CaseOut,
  CaseUpdate,
  CorrelationOut,
  DecisionIn,
  EntityGraph,
  ErrorBody,
  ErrorResponse,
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
import { fixturesApi } from "./fixtures";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, "") || "http://localhost:8000";

export const USE_FIXTURES = process.env.NEXT_PUBLIC_USE_FIXTURES === "true";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(body: ErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = body.status;
    this.code = body.code;
    this.details = body.details ?? null;
  }
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  return (
    typeof value === "object" &&
    value !== null &&
    "error" in value &&
    typeof (value as ErrorResponse).error === "object" &&
    (value as ErrorResponse).error !== null &&
    "message" in (value as ErrorResponse).error
  );
}

function isErrorBody(value: unknown): value is ErrorBody {
  return (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    "code" in value &&
    "message" in value
  );
}

async function withFixtures<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (err) {
    if (isErrorBody(err)) {
      throw new ApiError(err);
    }
    throw err;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const isFormData =
    typeof FormData !== "undefined" && init?.body instanceof FormData;

  let res: Response;
  try {
    res = await fetch(url, {
      ...init,
      headers: isFormData
        ? init?.headers
        : {
            "Content-Type": "application/json",
            ...init?.headers,
          },
      cache: "no-store",
    });
  } catch (err) {
    throw new ApiError({
      status: 0,
      code: "network_error",
      message:
        err instanceof Error
          ? `Cannot reach CaseMind backend at ${API_BASE_URL}: ${err.message}`
          : `Cannot reach CaseMind backend at ${API_BASE_URL}`,
      details: null,
    });
  }

  if (!res.ok) {
    let parsed: unknown = null;
    try {
      parsed = await res.json();
    } catch {
      // Non-JSON error response
    }

    if (isErrorResponse(parsed)) {
      throw new ApiError(parsed.error);
    }

    throw new ApiError({
      status: res.status,
      code: "http_error",
      message: res.statusText || `Request failed with status ${res.status}`,
      details: parsed,
    });
  }

  return (await res.json()) as T;
}

export async function getHealth(): Promise<Health> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.getHealth());
  return request<Health>("/health");
}

export async function getSystemStatus(): Promise<SystemStatus> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.getSystemStatus());
  return request<SystemStatus>("/system/status");
}

export async function listCases(): Promise<CaseOut[]> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.listCases());
  return request<CaseOut[]>("/cases");
}

export async function createCase(payload: CaseCreate): Promise<CaseOut> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.createCase(payload));
  return request<CaseOut>("/cases", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getCase(caseId: string): Promise<CaseOut> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.getCase(caseId));
  return request<CaseOut>(`/cases/${encodeURIComponent(caseId)}`);
}

export async function updateCase(
  caseId: string,
  payload: CaseUpdate,
): Promise<CaseOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.updateCase(caseId, payload));
  }
  return request<CaseOut>(`/cases/${encodeURIComponent(caseId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function getCaseAudit(
  caseId: string,
  limit = 500,
): Promise<AuditOut[]> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getCaseAudit(caseId, limit));
  }
  return request<AuditOut[]>(
    `/cases/${encodeURIComponent(caseId)}/audit?limit=${limit}`,
  );
}

export async function listFiles(caseId: string): Promise<EvidenceFileOut[]> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.listFiles(caseId));
  return request<EvidenceFileOut[]>(
    `/cases/${encodeURIComponent(caseId)}/files`,
  );
}

export async function uploadFiles(
  caseId: string,
  files: File[],
): Promise<EvidenceFileOut[]> {
  if (USE_FIXTURES) {
    throw new ApiError({
      status: 400,
      code: "fixtures_upload_disabled",
      message: "File upload is disabled in fixtures mode. Connect to the live backend server to upload files.",
      details: null,
    });
  }
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  return request<EvidenceFileOut[]>(
    `/cases/${encodeURIComponent(caseId)}/files`,
    {
      method: "POST",
      body: formData,
    },
  );
}

export async function getFile(
  caseId: string,
  fileId: string,
): Promise<EvidenceFileOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getFile(caseId, fileId));
  }
  return request<EvidenceFileOut>(
    `/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(fileId)}`,
  );
}

export function getFileContentUrl(
  caseId: string,
  fileId: string,
  download = false,
): string {
  const base = `${API_BASE_URL}/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(fileId)}/content`;
  return download ? `${base}?download=true` : base;
}

export async function getFileText(
  caseId: string,
  fileId: string,
): Promise<NumberedTextOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getFileText(caseId, fileId));
  }
  return request<NumberedTextOut>(
    `/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(fileId)}/text`,
  );
}

export async function getFileTranscript(
  caseId: string,
  fileId: string,
): Promise<TranscriptOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getFileTranscript(caseId, fileId));
  }
  return request<TranscriptOut>(
    `/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(fileId)}/transcript`,
  );
}

export async function setClockOffset(
  caseId: string,
  fileId: string,
  clockOffsetSeconds: number,
): Promise<EvidenceFileOut> {
  if (USE_FIXTURES) {
    return withFixtures(() =>
      fixturesApi.setClockOffset(caseId, fileId, clockOffsetSeconds),
    );
  }
  return request<EvidenceFileOut>(
    `/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(fileId)}/clock-offset`,
    {
      method: "PATCH",
      body: JSON.stringify({ clock_offset_seconds: clockOffsetSeconds }),
    },
  );
}

export async function verifyIntegrity(
  caseId: string,
): Promise<IntegrityReport> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.verifyIntegrity(caseId));
  }
  return request<IntegrityReport>(
    `/cases/${encodeURIComponent(caseId)}/verify-integrity`,
    { method: "POST" },
  );
}

export async function runPipeline(
  caseId: string,
  force = false,
): Promise<RunStarted> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.runPipeline(caseId, force));
  }
  return request<RunStarted>(
    `/cases/${encodeURIComponent(caseId)}/pipeline/run?force=${force}`,
    { method: "POST" },
  );
}

export async function getPipelineStatus(
  caseId: string,
  signal?: AbortSignal,
): Promise<PipelineStatus> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getPipelineStatus(caseId));
  }
  return request<PipelineStatus>(
    `/cases/${encodeURIComponent(caseId)}/pipeline/status`,
    { signal },
  );
}

export async function listFindings(
  caseId: string,
  params?: { finding_type?: FindingType; include_procedural?: boolean },
): Promise<FindingOut[]> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.listFindings(caseId, params));
  }
  const search = new URLSearchParams();
  if (params?.finding_type) search.set("finding_type", params.finding_type);
  if (params?.include_procedural !== undefined) {
    search.set("include_procedural", String(params.include_procedural));
  }
  const qs = search.toString();
  return request<FindingOut[]>(
    `/cases/${encodeURIComponent(caseId)}/findings${qs ? `?${qs}` : ""}`,
  );
}

export async function getFinding(
  caseId: string,
  findingId: string,
): Promise<FindingOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getFinding(caseId, findingId));
  }
  return request<FindingOut>(
    `/cases/${encodeURIComponent(caseId)}/findings/${encodeURIComponent(findingId)}`,
  );
}

export async function decideFinding(
  caseId: string,
  findingId: string,
  payload: DecisionIn,
): Promise<FindingOut> {
  if (USE_FIXTURES) {
    return withFixtures(() =>
      fixturesApi.decideFinding(caseId, findingId, payload),
    );
  }
  return request<FindingOut>(
    `/cases/${encodeURIComponent(caseId)}/findings/${encodeURIComponent(findingId)}/decision`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function verifyFinding(
  caseId: string,
  findingId: string,
  media = true,
): Promise<FindingOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.verifyFinding(caseId, findingId));
  }
  return request<FindingOut>(
    `/cases/${encodeURIComponent(caseId)}/findings/${encodeURIComponent(findingId)}/verify?media=${media}`,
    { method: "POST" },
  );
}

export async function getTimeline(
  caseId: string,
  includeProcedural = false,
): Promise<TimelineOut> {
  if (USE_FIXTURES) {
    return withFixtures(() =>
      fixturesApi.getTimeline(caseId, includeProcedural),
    );
  }
  return request<TimelineOut>(
    `/cases/${encodeURIComponent(caseId)}/timeline?include_procedural=${includeProcedural}`,
  );
}

export async function getCorrelation(caseId: string): Promise<CorrelationOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getCorrelation(caseId));
  }
  return request<CorrelationOut>(
    `/cases/${encodeURIComponent(caseId)}/correlation`,
  );
}

export async function getGraph(caseId: string): Promise<GraphOut> {
  if (USE_FIXTURES) return withFixtures(() => fixturesApi.getGraph(caseId));
  return request<GraphOut>(`/cases/${encodeURIComponent(caseId)}/graph`);
}

export async function listEntities(caseId: string): Promise<EntityGraph> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.listEntities(caseId));
  }
  return request<EntityGraph>(`/cases/${encodeURIComponent(caseId)}/entities`);
}

export async function getReport(caseId: string): Promise<ReportOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getReport(caseId));
  }
  return request<ReportOut>(`/cases/${encodeURIComponent(caseId)}/report`);
}

export async function generateReport(
  caseId: string,
  force = false,
): Promise<ReportOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.generateReport(caseId, force));
  }
  return request<ReportOut>(
    `/cases/${encodeURIComponent(caseId)}/report?force=${force}`,
    { method: "POST" },
  );
}

export function getReportMarkdownUrl(caseId: string): string {
  if (USE_FIXTURES) {
    return "/api/fixtures/report-markdown";
  }
  return `${API_BASE_URL}/cases/${encodeURIComponent(caseId)}/report/markdown`;
}

export async function getAskHistory(caseId: string): Promise<AskOut[]> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.getAskHistory(caseId));
  }
  return request<AskOut[]>(`/cases/${encodeURIComponent(caseId)}/ask`);
}

export async function askQuestion(
  caseId: string,
  question: string,
): Promise<AskOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.askQuestion(caseId, question));
  }
  return request<AskOut>(`/cases/${encodeURIComponent(caseId)}/ask`, {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

export async function listSnapshots(): Promise<SnapshotOut[]> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.listSnapshots());
  }
  return request<SnapshotOut[]>("/snapshots");
}

export async function loadSnapshot(
  payload?: Partial<SnapshotLoadIn>,
): Promise<SnapshotLoadOut> {
  if (USE_FIXTURES) {
    return withFixtures(() => fixturesApi.loadSnapshot(payload));
  }
  return request<SnapshotLoadOut>("/snapshots/load", {
    method: "POST",
    body: JSON.stringify({
      name: payload?.name ?? null,
      reset: payload?.reset ?? false,
    }),
  });
}
