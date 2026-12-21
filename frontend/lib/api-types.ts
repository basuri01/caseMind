import type { components } from "./types.generated";

export type Schemas = components["schemas"];

export type Health = Schemas["Health"];
export type SystemStatus = Schemas["SystemStatus"];
export type ModelUsage = Schemas["ModelUsage"];

export type CaseCreate = Schemas["CaseCreate"];
export type CaseUpdate = Schemas["CaseUpdate"];
export type CaseOut = Schemas["CaseOut"];
export type PipelineStatusCode = CaseOut["pipeline_status"];

export type AuditOut = Schemas["AuditOut"];

export type EvidenceFileOut = Schemas["EvidenceFileOut"];
export type EvidenceFileType = EvidenceFileOut["type"];
export type FileProcessingStatus = EvidenceFileOut["processing_status"];
export type ClockOffsetUpdate = Schemas["ClockOffsetUpdate"];

export type IntegrityItem = Schemas["IntegrityItem"];
export type IntegrityReport = Schemas["IntegrityReport"];

export type NumberedTextOut = Schemas["NumberedTextOut"];
export type TranscriptOut = Schemas["TranscriptOut"];
export type TranscriptSegment = Schemas["TranscriptSegment"];
export type SpokenValueOut = Schemas["SpokenValueOut"];

export type RunStarted = Schemas["RunStarted"];
export type PipelineStatus = Schemas["PipelineStatus"];
export type StageOut = Schemas["StageOut"];
export type StageName = StageOut["stage"];
export type StageStatus = StageOut["status"];

export type Locator = Schemas["Locator"];
export type CitationOut = Schemas["CitationOut"];
export type DecisionInfo = Schemas["DecisionInfo"];
export type DecisionIn = Schemas["DecisionIn"];

export type FindingOut = Schemas["FindingOut"];
export type FindingType = FindingOut["finding_type"];
export type FindingKind = FindingOut["kind"];
export type FindingCertainty = NonNullable<FindingOut["certainty"]>;
export type VerificationStatus = FindingOut["verification_status"];
export type OfficerDecision = FindingOut["officer_decision"];

export type TimelineEvent = Schemas["TimelineEvent"];
export type TimelineOut = Schemas["TimelineOut"];

export type ContradictionOut = Schemas["ContradictionOut"];
export type GapOut = Schemas["GapOut"];
export type LinkOut = Schemas["LinkOut"];
export type CoveredReference = Schemas["CoveredReference"];
export type ExcludedReference = Schemas["ExcludedReference"];
export type CorrelationOut = Schemas["CorrelationOut"];

export type GraphNode = Schemas["GraphNode"];
export type GraphEdge = Schemas["GraphEdge"];
export type GraphOut = Schemas["GraphOut"];

export type EntityOut = Schemas["EntityOut"];
export type EntityLinkOut = Schemas["EntityLinkOut"];
export type EntityGraph = Schemas["EntityGraph"];

export type ClaimCitation = Schemas["ClaimCitation"];
export type ReportFile = Schemas["ReportFile"];
export type ReportClaim = Schemas["ReportClaim"];
export type ReportSection = Schemas["ReportSection"];
export type DroppedClaim = Schemas["DroppedClaim"];
export type ReportOut = Schemas["ReportOut"];

export type AskIn = Schemas["AskIn"];
export type AskOut = Schemas["AskOut"];
export type AskConflict = Schemas["AskConflict"];

export type SnapshotOut = Schemas["SnapshotOut"];
export type SnapshotLoadIn = Schemas["SnapshotLoadIn"];
export type SnapshotLoadOut = Schemas["SnapshotLoadOut"];

export type ErrorBody = Schemas["ErrorBody"];
export type ErrorResponse = Schemas["ErrorResponse"];

export interface ValidationErrorDetail {
  location?: string;
  message?: string;
  type?: string;
}
