"use client";

import {
  BaseEdge,
  EdgeLabelRenderer,
  type EdgeProps,
} from "@xyflow/react";
import type { CaseFlowEdge } from "./layout";

export function ContradictionOrSameColArcEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  style,
  data,
}: EdgeProps<CaseFlowEdge>) {
  const graphEdge = data?.graphEdge;
  const side = data?.arcSide ?? "left";
  const arcIndex = data?.arcIndex ?? 0;

  const dy = Math.abs(targetY - sourceY);
  const spread = Math.max(95, Math.min(220, dy * 0.42)) + arcIndex * 34;
  const controlX = side === "left" ? Math.min(sourceX, targetX) - spread : Math.max(sourceX, targetX) + spread;

  const path = `M ${sourceX} ${sourceY} C ${controlX} ${sourceY}, ${controlX} ${targetY}, ${targetX} ${targetY}`;

  // Midpoint of cubic Bezier with symmetric controlX at t = 0.5
  const labelX = 0.125 * sourceX + 0.375 * controlX + 0.375 * controlX + 0.125 * targetX;
  const labelY = (sourceY + targetY) / 2;

  const isContradiction = graphEdge?.edge_type === "contradiction";
  const isPossibleLink = graphEdge?.edge_type === "possible_link";
  const isRejected = graphEdge?.officer_decision === "rejected";

  return (
    <>
      <BaseEdge id={id} path={path} style={style} />
      {graphEdge?.label && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: "all",
            }}
            className={`nodrag nopan rounded-md border px-2 py-0.5 text-[11px] font-medium shadow-md ${
              isRejected ? "opacity-45" : "opacity-100"
            } ${
              isContradiction
                ? "border-[rgba(229,57,70,0.45)] bg-[#1C1215] text-[#FF6B76]"
                : isPossibleLink
                  ? "border-[rgba(245,185,66,0.40)] bg-[#1B1812] text-[#F5B942]"
                  : "border-[#24242C] bg-[#141419] text-[#A1A1AA]"
            }`}
          >
            {isContradiction ? `Contradiction: ${graphEdge.label}` : graphEdge.label}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
