"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type EdgeTypes,
  type NodeTypes,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ExternalLink,
  Network,
  PanelRightOpen,
  RotateCcw,
  X,
} from "lucide-react";
import type {
  EvidenceFileOut,
  FindingOut,
  GraphNode,
  GraphOut,
  PipelineStatusCode,
} from "@/lib/api-types";
import { ApiError, getGraph, listFindings } from "@/lib/api";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBox } from "@/components/ui/ErrorBox";
import { HashDisplay } from "@/components/ui/HashDisplay";
import { Spinner } from "@/components/ui/Spinner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ContradictionOrSameColArcEdge } from "./GraphEdges";
import { EntityGraphNode, EvidenceGraphNode } from "./GraphNodes";
import {
  buildGraphLayout,
  type CaseFlowEdge,
  type CaseFlowNode,
} from "./layout";

interface GraphTabProps {
  caseId: string;
  files: EvidenceFileOut[];
  pipelineStatus?: PipelineStatusCode;
  refreshKey: number;
  onSelectFinding: (findingId: string) => void;
  onOpenFile: (file: EvidenceFileOut) => void;
}

const NODE_TYPES: NodeTypes = {
  evidence: EvidenceGraphNode,
  entity: EntityGraphNode,
};

const EDGE_TYPES: EdgeTypes = {
  arc: ContradictionOrSameColArcEdge,
};

type EdgeFilter = "all" | "analysis" | "hide_rejected";

function GraphCanvasInner({
  graph,
  findingsMap,
  files,
  onSelectFinding,
  onOpenFile,
}: {
  graph: GraphOut;
  findingsMap: Map<string, FindingOut>;
  files: EvidenceFileOut[];
  onSelectFinding: (findingId: string) => void;
  onOpenFile: (file: EvidenceFileOut) => void;
}) {
  const { fitView } = useReactFlow();
  const [edgeFilter, setEdgeFilter] = useState<EdgeFilter>("all");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [layoutVersion, setLayoutVersion] = useState(0);

  const layoutResult = useMemo(
    () => buildGraphLayout(graph, { selectedNodeId, edgeFilter }),
    [graph, selectedNodeId, edgeFilter],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState<CaseFlowNode>(
    layoutResult.nodes,
  );
  const [edges, setEdges, onEdgesChange] = useEdgesState<CaseFlowEdge>(
    layoutResult.edges,
  );

  useEffect(() => {
    setNodes(layoutResult.nodes);
    setEdges(layoutResult.edges);
  }, [layoutResult, setNodes, setEdges]);

  // Fit view cleanly on initial load and whenever Reset layout is pressed
  useEffect(() => {
    const timer = setTimeout(() => {
      fitView({ padding: 0.14, duration: 220 });
    }, 40);
    return () => clearTimeout(timer);
  }, [fitView, graph.case_id, layoutVersion]);

  const selectedGraphNode: GraphNode | null = useMemo(
    () => graph.nodes.find((n) => n.id === selectedNodeId) ?? null,
    [graph.nodes, selectedNodeId],
  );

  const selectedEvidenceFile = useMemo(() => {
    if (!selectedGraphNode || selectedGraphNode.node_type !== "evidence") {
      return null;
    }
    return files.find((f) => f.id === selectedGraphNode.ref_id) ?? null;
  }, [selectedGraphNode, files]);

  const linkedFindings = useMemo(() => {
    if (!selectedGraphNode) return [];
    const seen = new Set<string>();
    const list: FindingOut[] = [];
    for (const fid of selectedGraphNode.finding_ids ?? []) {
      if (seen.has(fid)) continue;
      seen.add(fid);
      const found = findingsMap.get(fid);
      if (found) list.push(found);
    }
    return list;
  }, [selectedGraphNode, findingsMap]);

  const connectedEdges = useMemo(() => {
    if (!selectedGraphNode) return [];
    return graph.edges.filter(
      (e) =>
        e.source === selectedGraphNode.id || e.target === selectedGraphNode.id,
    );
  }, [graph.edges, selectedGraphNode]);

  const nodeLabelById = useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n.label])),
    [graph.nodes],
  );

  function handleResetLayout() {
    setSelectedNodeId(null);
    setLayoutVersion((v) => v + 1);
  }

  const attrs = selectedGraphNode?.attributes ?? {};
  const sha256 = typeof attrs.sha256 === "string" ? attrs.sha256 : null;
  const description =
    typeof attrs.description === "string" ? attrs.description : null;
  const aliases = Array.isArray(attrs.aliases)
    ? (attrs.aliases as string[])
    : [];
  const identifiers = Array.isArray(attrs.identifiers)
    ? (attrs.identifiers as string[])
    : [];
  const appearanceOnly = attrs.appearance_only === true;

  return (
    <div className="space-y-3">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#24242C] bg-[#141419] px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="Graph edge filter"
            className="flex flex-wrap items-center gap-1.5"
          >
            {(
              [
                { id: "all", label: "All edges" },
                { id: "analysis", label: "Contradictions & Links" },
                { id: "hide_rejected", label: "Hide rejected" },
              ] as { id: EdgeFilter; label: string }[]
            ).map((opt) => {
              const active = edgeFilter === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setEdgeFilter(opt.id)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                    active
                      ? "border-[#E53946] bg-[rgba(229,57,70,0.16)] text-[#F4F4F6]"
                      : "border-[#24242C] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={handleResetLayout}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Reset layout</span>
          </button>
        </div>

        {/* Legend */}
        <div className="flex flex-wrap items-center gap-4 text-[11px] text-[#A1A1AA]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-4 rounded-sm border border-[#2E2E38] bg-[#141419]" />
            Evidence
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-4 rounded-full border border-[#24242C] bg-[#17171D]" />
            Entity
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 bg-[#E53946]" />
            Contradiction
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t-2 border-dashed border-[#F5B942]" />
            Possible link
          </span>
        </div>
      </div>

      {/* Canvas + Optional Side Inspector */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div
          className={`relative h-[560px] overflow-hidden rounded-2xl border border-[#24242C] bg-[#0E0E12] ${
            selectedGraphNode ? "lg:col-span-8" : "lg:col-span-12"
          }`}
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            edgeTypes={EDGE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={(_, node) => setSelectedNodeId(node.id)}
            onEdgeClick={(_, edge) => {
              const fid = edge.data?.graphEdge?.finding_id;
              if (fid) onSelectFinding(fid);
            }}
            onPaneClick={() => setSelectedNodeId(null)}
            minZoom={0.25}
            maxZoom={1.75}
            proOptions={{ hideAttribution: true }}
          >
            <Background
              variant={BackgroundVariant.Dots}
              color="#252530"
              gap={20}
              size={1.3}
            />
            <Controls showInteractive={false} />
            <MiniMap
              pannable
              zoomable
              nodeColor={(n) =>
                n.type === "evidence" ? "#E53946" : "#3F3F4B"
              }
              maskColor="rgba(11, 11, 14, 0.72)"
            />
          </ReactFlow>
        </div>

        {/* Node Detail Side Panel */}
        {selectedGraphNode && (
          <aside
            aria-label="Selected graph node details"
            className="flex h-[560px] flex-col overflow-hidden rounded-2xl border border-[#24242C] bg-[#141419] lg:col-span-4"
          >
            <div className="flex items-start justify-between gap-2 border-b border-[#22222A] bg-[#0E0E12] px-4 py-3.5">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-md border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#A1A1AA]">
                    {selectedGraphNode.node_type === "evidence"
                      ? `Evidence · ${selectedGraphNode.file_type ?? "file"}`
                      : `Entity · ${selectedGraphNode.entity_type ?? "entity"}`}
                  </span>
                  {appearanceOnly && (
                    <span className="rounded-md border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.12)] px-2 py-0.5 text-[10px] font-medium text-[#F5B942]">
                      Appearance only
                    </span>
                  )}
                </div>
                <h2 className="devanagari-text truncate text-sm font-semibold text-[#F4F4F6]">
                  {selectedGraphNode.label}
                </h2>
              </div>

              <button
                type="button"
                onClick={() => setSelectedNodeId(null)}
                aria-label="Close node inspector"
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[#2E2E38] bg-[#1C1C23] text-[#A1A1AA] hover:bg-[#24242D] hover:text-[#F4F4F6]"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-4 text-xs">
              {/* Metadata & Attributes */}
              <div className="space-y-2 rounded-xl border border-[#24242C] bg-[#17171D] p-3">
                {description && (
                  <p className="devanagari-text text-[#F4F4F6]">{description}</p>
                )}
                {sha256 && <HashDisplay hash={sha256} />}
                {identifiers.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {identifiers.map((ident) => (
                      <span
                        key={ident}
                        className="rounded border border-[#2E2E38] bg-[#141419] px-2 py-0.5 font-mono text-[11px] text-[#F4F4F6]"
                      >
                        {ident}
                      </span>
                    ))}
                  </div>
                )}
                {aliases.length > 0 && (
                  <p className="devanagari-text text-[#A1A1AA]">
                    Aliases: {aliases.join(", ")}
                  </p>
                )}
                {selectedEvidenceFile && (
                  <button
                    type="button"
                    onClick={() => onOpenFile(selectedEvidenceFile)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1.5 text-xs font-medium text-[#F4F4F6] hover:bg-[#24242D]"
                  >
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Open file in viewer</span>
                  </button>
                )}
              </div>

              {/* Connected Relations */}
              {connectedEdges.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#A1A1AA]">
                    Connections ({connectedEdges.length})
                  </h3>
                  <ul className="space-y-1.5">
                    {connectedEdges.map((edge) => {
                      const otherId =
                        edge.source === selectedGraphNode.id
                          ? edge.target
                          : edge.source;
                      const otherLabel = nodeLabelById.get(otherId) ?? otherId;
                      const isContra = edge.edge_type === "contradiction";
                      const isLink = edge.edge_type === "possible_link";
                      return (
                        <li
                          key={edge.id}
                          className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 ${
                            isContra
                              ? "border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.10)]"
                              : isLink
                                ? "border-[rgba(245,185,66,0.30)] bg-[rgba(245,185,66,0.08)]"
                                : "border-[#24242C] bg-[#17171D]"
                          }`}
                        >
                          <div className="min-w-0">
                            <span
                              className={`text-[11px] font-medium ${
                                isContra
                                  ? "text-[#FF6B76]"
                                  : isLink
                                    ? "text-[#F5B942]"
                                    : "text-[#A1A1AA]"
                              }`}
                            >
                              {edge.label ?? edge.edge_type}
                            </span>
                            <p className="devanagari-text truncate text-xs text-[#F4F4F6]">
                              {otherLabel}
                            </p>
                          </div>
                          {edge.finding_id && (
                            <button
                              type="button"
                              onClick={() => onSelectFinding(edge.finding_id!)}
                              className="shrink-0 rounded border border-[#2E2E38] bg-[#1C1C23] px-2 py-0.5 text-[11px] text-[#F4F4F6] hover:bg-[#24242D]"
                            >
                              Inspect
                            </button>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              {/* Mentions & Linked Findings */}
              <div className="space-y-2">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#A1A1AA]">
                  Linked Findings ({(selectedGraphNode.finding_ids ?? []).length})
                </h3>
                {linkedFindings.length === 0 ? (
                  <p className="text-xs text-[#71717A]">
                    No findings attached to this node.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {linkedFindings.map((f) => (
                      <li key={f.id}>
                        <button
                          type="button"
                          onClick={() => onSelectFinding(f.id)}
                          className="w-full space-y-2 rounded-xl border border-[#24242C] bg-[#17171D] p-3 text-left transition-colors hover:border-[#3A3A48] hover:bg-[#1C1C23]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1.5">
                            <span className="rounded bg-[#141419] px-1.5 py-0.5 text-[10px] font-medium uppercase text-[#A1A1AA]">
                              {f.finding_type}
                            </span>
                            <div className="flex items-center gap-1.5">
                              <StatusBadge
                                status={f.verification_status}
                                kind="verification"
                              />
                              <StatusBadge
                                status={f.officer_decision}
                                kind="decision"
                              />
                            </div>
                          </div>
                          <p className="devanagari-text line-clamp-3 text-xs text-[#F4F4F6]">
                            {f.text}
                          </p>
                          <span className="inline-flex items-center gap-1 text-[11px] text-[#A1A1AA]">
                            <PanelRightOpen
                              className="h-3 w-3"
                              aria-hidden="true"
                            />
                            Open traceability
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

export function GraphTab({
  caseId,
  files,
  pipelineStatus,
  refreshKey,
  onSelectFinding,
  onOpenFile,
}: GraphTabProps) {
  const [graph, setGraph] = useState<GraphOut | null>(null);
  const [findingsMap, setFindingsMap] = useState<Map<string, FindingOut>>(
    new Map(),
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{
    message: string;
    code?: string;
    status?: number;
  } | null>(null);

  const loadGraphData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [g, fList] = await Promise.all([
        getGraph(caseId),
        listFindings(caseId, { include_procedural: true }).catch(() => []),
      ]);
      setGraph(g);
      setFindingsMap(new Map(fList.map((f) => [f.id, f])));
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
              : "Failed to load evidence graph.",
        });
      }
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    let active = true;

    Promise.all([
      getGraph(caseId),
      listFindings(caseId, { include_procedural: true }).catch(() => []),
    ])
      .then(([g, fList]) => {
        if (!active) return;
        setGraph(g);
        setFindingsMap(new Map(fList.map((f) => [f.id, f])));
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
                : "Failed to load evidence graph.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [caseId, refreshKey]);

  if (loading && !graph) {
    return (
      <div className="flex min-h-[260px] items-center justify-center rounded-2xl border border-[#24242C] bg-[#141419]">
        <Spinner size="md" label="Building evidence connection graph…" />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorBox
        title="Could not load graph"
        message={error.message}
        code={error.code}
        status={error.status}
        onRetry={loadGraphData}
      />
    );
  }

  if (!graph || graph.nodes.length === 0) {
    return (
      <EmptyState
        title={
          pipelineStatus === "not_run"
            ? "Graph not generated yet"
            : "No graph nodes available"
        }
        description={
          pipelineStatus === "not_run"
            ? "Upload evidence files and run analysis to generate entities, relations, contradictions, and possible links."
            : "No evidence files or extracted entities were found for this case."
        }
        icon={<Network className="h-5 w-5" aria-hidden="true" />}
      />
    );
  }

  return (
    <ReactFlowProvider>
      <GraphCanvasInner
        graph={graph}
        findingsMap={findingsMap}
        files={files}
        onSelectFinding={onSelectFinding}
        onOpenFile={onOpenFile}
      />
    </ReactFlowProvider>
  );
}
