import type {
  EvidenceFileType,
  FindingCertainty,
  FindingKind,
  OfficerDecision,
  PipelineStatusCode,
  VerificationStatus,
} from "./api-types";

export function shortenHash(hash: string, prefix = 8, suffix = 6): string {
  if (!hash) return "—";
  if (hash.length <= prefix + suffix + 1) return hash;
  return `${hash.slice(0, prefix)}…${hash.slice(-suffix)}`;
}

export function shortenId(id: string): string {
  if (!id) return "—";
  if (id.length <= 12) return id;
  return `${id.slice(0, 4)}…${id.slice(-8)}`;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unitIdx = 0;
  while (value >= 1024 && unitIdx < units.length - 1) {
    value /= 1024;
    unitIdx += 1;
  }
  return `${value.toFixed(value >= 10 ? 1 : 2)} ${units[unitIdx]}`;
}

export function formatIsoTimestamp(iso: string, timeZone?: string): string {
  try {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return iso;
    return new Intl.DateTimeFormat("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: timeZone || "Asia/Kolkata",
    }).format(date);
  } catch {
    return iso;
  }
}

export function formatIncidentDate(dateStr: string | null): string {
  if (!dateStr) return "Date not set";
  return dateStr;
}

function format12HourClock(hhmmss: string): string {
  const parts = hhmmss.split(":");
  if (parts.length < 2) return hhmmss;
  const hour24 = Number(parts[0]);
  const minute = Number(parts[1]);
  if (!Number.isFinite(hour24) || !Number.isFinite(minute)) return hhmmss;
  const period = hour24 >= 12 ? "PM" : "AM";
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12;
  const minStr = String(minute).padStart(2, "0");
  return `${hour12}:${minStr} ${period}`;
}

export function formatCaseLocalTime(
  localTime: string | null,
  localEnd: string | null,
  approximate: boolean,
): { timeLabel: string; dateLabel: string | null } {
  if (!localTime) {
    return { timeLabel: "Untimed", dateLabel: null };
  }

  const [datePart, timePart] = localTime.split(" ");
  if (!timePart) {
    return {
      timeLabel: approximate ? `≈ ${localTime}` : localTime,
      dateLabel: null,
    };
  }

  const startStr = format12HourClock(timePart);
  let rangeStr = startStr;

  if (localEnd) {
    const [, endTimePart] = localEnd.split(" ");
    if (endTimePart) {
      rangeStr = `${startStr} – ${format12HourClock(endTimePart)}`;
    }
  }

  return {
    timeLabel: approximate ? `≈ ${rangeStr}` : rangeStr,
    dateLabel: datePart ?? null,
  };
}

export function pipelineStatusLabel(status: PipelineStatusCode): string {
  switch (status) {
    case "not_run":
      return "Not run";
    case "running":
      return "Running";
    case "done":
      return "Completed";
    case "done_with_errors":
      return "Completed with errors";
    case "failed":
      return "Failed";
  }
}

export function verificationStatusLabel(status: VerificationStatus): string {
  switch (status) {
    case "verified":
      return "Verified";
    case "unverified":
      return "Unverified";
    case "failed":
      return "Failed";
    case "pending":
      return "Pending";
  }
}

export function decisionLabel(decision: OfficerDecision): string {
  switch (decision) {
    case "approved":
      return "Approved";
    case "rejected":
      return "Rejected";
    case "pending":
      return "In review";
  }
}

export function certaintyLabel(certainty: FindingCertainty): string {
  switch (certainty) {
    case "direct":
      return "Direct";
    case "paraphrase":
      return "Paraphrase";
    case "inferred":
      return "Inferred";
  }
}

export function kindLabel(kind: FindingKind): string {
  return kind === "observation" ? "Observation" : "Inference";
}

export function fileTypeLabel(type: EvidenceFileType): string {
  switch (type) {
    case "document":
      return "Document";
    case "image":
      return "Image";
    case "audio":
      return "Audio";
    case "video":
      return "Video";
  }
}
