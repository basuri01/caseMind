import type { Edge, Node } from "@xyflow/react";
import type { GraphEdge, GraphNode, GraphOut } from "@/lib/api-types";

export interface CaseNodeData extends Record<string, unknown> {
  graphNode: GraphNode;
  selected?: boolean;
  dimmed?: boolean;
}

export interface CaseEdgeData extends Record<string, unknown> {
  graphEdge: GraphEdge;
  arcSide?: "left" | "right";
  arcIndex?: number;
}

export type CaseFlowNode = Node<CaseNodeData, "evidence" | "entity">;
export type CaseFlowEdge = Edge<CaseEdgeData, "arc" | "smoothstep">;

const COL_EVIDENCE_X = 200;
const COL_PRIMARY_ENTITY_X = 590;
const COL_SECONDARY_ENTITY_X = 980;

const EVIDENCE_GAP_Y = 132;
const ENTITY_GAP_Y = 112;

const PRIMARY_ENTITY_TYPES = new Set([
  "person",
  "vehicle",
  "phone",
  "organization",
]);

function getColumnForNode(node: GraphNode): 0 | 1 | 2 {
  if (node.node_type === "evidence") return 0;
  if (node.entity_type && PRIMARY_ENTITY_TYPES.has(node.entity_type)) return 1;
  return 2;
}

export function buildGraphLayout(
  graph: GraphOut,
  options: {
    selectedNodeId?: string | null;
    edgeFilter: "all" | "analysis" | "hide_rejected";
  },
): { nodes: CaseFlowNode[]; edges: CaseFlowEdge[] } {
  const { selectedNodeId, edgeFilter } = options;

  const visibleApiEdges = graph.edges.filter((e) => {
    if (edgeFilter === "analysis") {
      return e.edge_type === "contradiction" || e.edge_type === "possible_link";
    }
    if (edgeFilter === "hide_rejected") {
      return e.officer_decision !== "rejected";
    }
    return true;
  });

  // Partition nodes into 3 semantic columns
  const col0: GraphNode[] = [];
  const col1: GraphNode[] = [];
  const col2: GraphNode[] = [];

  for (const node of graph.nodes) {
    const col = getColumnForNode(node);
    if (col === 0) col0.push(node);
    else if (col === 1) col1.push(node);
    else col2.push(node);
  }

  // Order column 0 (evidence) so nodes with contradictions come together cleanly
  const contradictionFileIds = new Set<string>();
  for (const e of graph.edges) {
    if (e.edge_type === "contradiction") {
      contradictionFileIds.add(e.source);
      contradictionFileIds.add(e.target);
    }
  }
  col0.sort((a, b) => {
    const aContra = contradictionFileIds.has(a.id) ? 0 : 1;
    const bContra = contradictionFileIds.has(b.id) ? 0 : 1;
    if (aContra !== bContra) return aContra - bContra;
    return (b.finding_ids ?? []).length - (a.finding_ids ?? []).length;
  });

  const positions = new Map<string, { x: number; y: number; col: 0 | 1 | 2 }>();
  col0.forEach((n, idx) => {
    positions.set(n.id, { x: COL_EVIDENCE_X, y: idx * EVIDENCE_GAP_Y, col: 0 });
  });

  // Build adjacency map for barycenter vertical ordering
  const neighbors = new Map<string, Set<string>>();
  for (const e of graph.edges) {
    if (!neighbors.has(e.source)) neighbors.set(e.source, new Set());
    if (!neighbors.has(e.target)) neighbors.set(e.target, new Set());
    neighbors.get(e.source)!.add(e.target);
    neighbors.get(e.target)!.add(e.source);
  }

  const computeBarycenter = (nodeId: string, fallbackIdx: number): number => {
    const adj = neighbors.get(nodeId);
    if (!adj || adj.size === 0) return 10000 + fallbackIdx;
    let sum = 0;
    let count = 0;
    for (const nbr of adj) {
      const pos = positions.get(nbr);
      if (pos) {
        sum += pos.y;
        count += 1;
      }
    }
    return count > 0 ? sum / count : 10000 + fallbackIdx;
  };

  // Order column 1 using column 0 barycenters
  const col1WithScore = col1.map((n, i) => ({
    node: n,
    score: computeBarycenter(n.id, i),
  }));
  col1WithScore.sort((a, b) => a.score - b.score || a.node.label.localeCompare(b.node.label));

  // Center column 1 vertically relative to column 0
  const col0Height = Math.max(0, (col0.length - 1) * EVIDENCE_GAP_Y);
  const col1Height = Math.max(0, (col1WithScore.length - 1) * ENTITY_GAP_Y);
  const col1OffsetY = Math.round((col0Height - col1Height) / 2);

  col1WithScore.forEach(({ node }, idx) => {
    positions.set(node.id, {
      x: COL_PRIMARY_ENTITY_X,
      y: col1OffsetY + idx * ENTITY_GAP_Y,
      col: 1,
    });
  });

  // Order column 2 using column 0 + column 1 barycenters
  const col2WithScore = col2.map((n, i) => ({
    node: n,
    score: computeBarycenter(n.id, i),
  }));
  col2WithScore.sort((a, b) => a.score - b.score || a.node.label.localeCompare(b.node.label));

  const col2Height = Math.max(0, (col2WithScore.length - 1) * ENTITY_GAP_Y);
  const col2OffsetY = Math.round((col0Height - col2Height) / 2);

  col2WithScore.forEach(({ node }, idx) => {
    positions.set(node.id, {
      x: COL_SECONDARY_ENTITY_X,
      y: col2OffsetY + idx * ENTITY_GAP_Y,
      col: 2,
    });
  });

  // Highlight connected neighborhood when a node is selected
  const connectedToSelected = new Set<string>();
  if (selectedNodeId) {
    connectedToSelected.add(selectedNodeId);
    for (const e of visibleApiEdges) {
      if (e.source === selectedNodeId) connectedToSelected.add(e.target);
      if (e.target === selectedNodeId) connectedToSelected.add(e.source);
    }
  }

  const flowNodes: CaseFlowNode[] = graph.nodes.map((node) => {
    const pos = positions.get(node.id) ?? { x: 0, y: 0, col: 1 };
    const isDimmed =
      Boolean(selectedNodeId) && !connectedToSelected.has(node.id);
    return {
      id: node.id,
      type: node.node_type,
      position: { x: pos.x, y: pos.y },
      data: {
        graphNode: node,
        selected: selectedNodeId === node.id,
        dimmed: isDimmed,
      },
    };
  });

  // Track same-column arc indices so multiple arcs don't overlap
  let leftArcCounter = 0;
  let rightArcCounter = 0;

  const flowEdges: CaseFlowEdge[] = visibleApiEdges.map((edge) => {
    const srcPos = positions.get(edge.source);
    const tgtPos = positions.get(edge.target);
    const sameColumn = srcPos && tgtPos && srcPos.col === tgtPos.col;

    const isRejected = edge.officer_decision === "rejected";
    const isContradiction = edge.edge_type === "contradiction";
    const isPossibleLink = edge.edge_type === "possible_link";
    const isMentioned = edge.edge_type === "mentioned_in";

    const touchesSelected =
      !selectedNodeId ||
      edge.source === selectedNodeId ||
      edge.target === selectedNodeId;

    const baseOpacity = isRejected ? 0.3 : touchesSelected ? 1 : 0.22;

    if (isContradiction && sameColumn && srcPos.col === 0) {
      const arcIndex = leftArcCounter++;
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        sourceHandle: "left-out",
        targetHandle: "left-in",
        type: "arc",
        data: { graphEdge: edge, arcSide: "left", arcIndex },
        style: {
          stroke: "#E53946",
          strokeWidth: 2.5,
          opacity: baseOpacity,
        },
        zIndex: 20,
      };
    }

    if (sameColumn) {
      const arcIndex = rightArcCounter++;
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        sourceHandle: "right-out",
        targetHandle: "right-in",
        type: "arc",
        data: { graphEdge: edge, arcSide: "right", arcIndex },
        style: {
          stroke: isPossibleLink ? "#F5B942" : "#71717A",
          strokeWidth: isPossibleLink ? 2 : 1.5,
          strokeDasharray: isPossibleLink ? "6 4" : undefined,
          opacity: baseOpacity,
        },
        zIndex: isPossibleLink ? 15 : 5,
      };
    }

    const leftToRight = (srcPos?.x ?? 0) <= (tgtPos?.x ?? 0);
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: leftToRight ? "right-out" : "left-out",
      targetHandle: leftToRight ? "left-in" : "right-in",
      type: "smoothstep",
      label: isMentioned ? undefined : (edge.label ?? undefined),
      labelStyle: {
        fill: isContradiction
          ? "#FF6B76"
          : isPossibleLink
            ? "#F5B942"
            : "#A1A1AA",
        fontSize: 11,
        fontWeight: 500,
      },
      labelBgStyle: {
        fill: "#141419",
        fillOpacity: 0.94,
        stroke: "#24242C",
        strokeWidth: 1,
      },
      labelBgPadding: [6, 3],
      labelBgBorderRadius: 6,
      data: { graphEdge: edge },
      style: {
        stroke: isContradiction
          ? "#E53946"
          : isPossibleLink
            ? "#F5B942"
            : isMentioned
              ? "#343442"
              : "#71717A",
        strokeWidth: isContradiction ? 2.5 : isPossibleLink ? 2 : isMentioned ? 1 : 1.5,
        strokeDasharray: isPossibleLink ? "6 4" : undefined,
        opacity: baseOpacity,
      },
      zIndex: isContradiction ? 20 : isPossibleLink ? 15 : 1,
    };
  });

  return { nodes: flowNodes, edges: flowEdges };
}
