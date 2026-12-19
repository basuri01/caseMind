"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import {
  Building2,
  Car,
  FileText,
  Image as ImageIcon,
  MapPin,
  Package,
  Phone,
  User,
  Video,
  Volume2,
} from "lucide-react";
import type { EvidenceFileType } from "@/lib/api-types";
import type { CaseFlowNode } from "./layout";

function EvidenceIcon({ fileType }: { fileType?: EvidenceFileType | null }) {
  switch (fileType) {
    case "image":
      return <ImageIcon className="h-4 w-4 shrink-0 text-[#F4F4F6]" aria-hidden="true" />;
    case "audio":
      return <Volume2 className="h-4 w-4 shrink-0 text-[#F4F4F6]" aria-hidden="true" />;
    case "video":
      return <Video className="h-4 w-4 shrink-0 text-[#F4F4F6]" aria-hidden="true" />;
    default:
      return <FileText className="h-4 w-4 shrink-0 text-[#F4F4F6]" aria-hidden="true" />;
  }
}

function EntityIcon({ entityType }: { entityType?: string | null }) {
  switch (entityType) {
    case "person":
      return <User className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "vehicle":
      return <Car className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "phone":
      return <Phone className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "place":
      return <MapPin className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "organization":
      return <Building2 className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    default:
      return <Package className="h-4 w-4 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
  }
}

function DualHandles() {
  return (
    <>
      <Handle
        id="left-in"
        type="target"
        position={Position.Left}
        className="!h-2 !w-2 !border-[#2E2E38] !bg-[#1C1C23] !opacity-0"
      />
      <Handle
        id="left-out"
        type="source"
        position={Position.Left}
        className="!h-2 !w-2 !border-[#2E2E38] !bg-[#1C1C23] !opacity-0"
      />
      <Handle
        id="right-in"
        type="target"
        position={Position.Right}
        className="!h-2 !w-2 !border-[#2E2E38] !bg-[#1C1C23] !opacity-0"
      />
      <Handle
        id="right-out"
        type="source"
        position={Position.Right}
        className="!h-2 !w-2 !border-[#2E2E38] !bg-[#1C1C23] !opacity-0"
      />
    </>
  );
}

export function EvidenceGraphNode({ data }: NodeProps<CaseFlowNode>) {
  const { graphNode, selected, dimmed } = data;
  const findingCount = (graphNode.finding_ids ?? []).length;

  return (
    <div
      className={`w-[240px] rounded-xl border bg-[#141419] px-3.5 py-2.5 shadow-lg transition-opacity ${
        selected
          ? "border-[#E53946] ring-2 ring-[rgba(229,57,70,0.28)]"
          : "border-[#2E2E38] hover:border-[#424252]"
      } ${dimmed ? "opacity-35" : "opacity-100"}`}
    >
      <DualHandles />
      <div className="flex items-start gap-2.5">
        <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23]">
          <EvidenceIcon fileType={graphNode.file_type} />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-[#F4F4F6]">
            {graphNode.label}
          </p>
          <p className="mt-0.5 font-mono text-[10px] uppercase tracking-wide text-[#71717A] tabular-nums">
            {graphNode.file_type ?? "file"} · {findingCount} findings
          </p>
        </div>
      </div>
    </div>
  );
}

export function EntityGraphNode({ data }: NodeProps<CaseFlowNode>) {
  const { graphNode, selected, dimmed } = data;
  const attrs = graphNode.attributes ?? {};
  const appearanceOnly = attrs.appearance_only === true;
  const mentionCount =
    typeof attrs.mention_count === "number" ? attrs.mention_count : null;

  return (
    <div
      className={`w-[252px] rounded-2xl border bg-[#17171D] px-3.5 py-2.5 shadow-md transition-opacity ${
        selected
          ? "border-[#E53946] ring-2 ring-[rgba(229,57,70,0.28)]"
          : "border-[#24242C] hover:border-[#3A3A48]"
      } ${dimmed ? "opacity-35" : "opacity-100"}`}
    >
      <DualHandles />
      <div className="flex items-start gap-2.5">
        <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#2E2E38] bg-[#141419]">
          <EntityIcon entityType={graphNode.entity_type} />
        </div>
        <div className="min-w-0 flex-1">
          <p className="devanagari-text truncate text-xs font-medium text-[#F4F4F6]">
            {graphNode.label}
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-[#71717A]">
            <span className="uppercase tracking-wide">
              {graphNode.entity_type ?? "entity"}
            </span>
            {mentionCount !== null && (
              <span className="font-mono tabular-nums">· {mentionCount}×</span>
            )}
            {appearanceOnly && (
              <span className="rounded border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.12)] px-1.5 py-0.2 text-[9px] font-medium text-[#F5B942]">
                Appearance
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
