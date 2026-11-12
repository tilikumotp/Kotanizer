import {
  Background,
  Controls,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ArrowDown, CircleAlert, Eye, GitBranch, ListOrdered, Network } from "lucide-react";
import { useMemo, useState } from "react";
import { fileName } from "../lib/paths";
import type { Analysis } from "../types";

export function DagVisualizer({
  analysis,
  onPreview,
}: {
  analysis: Analysis;
  onPreview?: (path: string) => void;
}) {
  const ordered = analysis.ordered_paths;
  const [viewMode, setViewMode] = useState<"graph" | "list">("graph");
  const [selectedPath, setSelectedPath] = useState<string | null>(null);

  const clusterByPath = useMemo(() => {
    const map = new Map<string, string>();
    for (const cluster of analysis.clusters) {
      for (const docPath of cluster.document_paths) {
        map.set(docPath, cluster.folder_name);
      }
    }
    return map;
  }, [analysis.clusters]);

  const activePath = useMemo(() => {
    if (selectedPath && ordered.includes(selectedPath)) return selectedPath;
    return ordered[0] ?? null;
  }, [ordered, selectedPath]);

  const { nodes, edges } = useMemo(() => {
    const builtNodes: Node[] = [];
    const builtEdges: Edge[] = [];
    const columns = ordered.length > 4 ? 2 : 1;
    const xGap = 280;
    const yGap = 104;

    ordered.forEach((path, index) => {
      const row = Math.floor(index / columns);
      const col = columns === 1 ? 0 : row % 2 === 0 ? index % columns : columns - 1 - (index % columns);
      const clusterName = clusterByPath.get(path);
      const isSelected = path === activePath;

      builtNodes.push({
        id: path,
        position: { x: col * xGap + 16, y: row * yGap + 16 },
        sourcePosition: Position.Bottom,
        targetPosition: Position.Top,
        data: {
          label: (
            <div className={`dag-node-card${isSelected ? " selected" : ""}`}>
              <div className="dag-node-top">
                <span className="dag-node-step">#{String(index + 1).padStart(2, "0")}</span>
                {clusterName && <span className="dag-node-cluster">{clusterName}</span>}
              </div>
              <strong className="dag-node-title" title={fileName(path)}>
                {fileName(path)}
              </strong>
            </div>
          ),
        },
        style: {
          background: "transparent",
          border: "none",
          padding: 0,
          width: 244,
        },
      });
    });

    const explicitPairs = new Set<string>();
    analysis.edges.forEach((edge, idx) => {
      const sourceIdx = ordered.indexOf(edge.source);
      const targetIdx = ordered.indexOf(edge.target);
      if (sourceIdx === -1 || targetIdx === -1) return;
      explicitPairs.add(`${edge.source}->${edge.target}`);
      if (Math.abs(targetIdx - sourceIdx) > 1 && ordered.length > 2) return;
      builtEdges.push({
        id: `prereq-${idx}`,
        source: edge.source,
        target: edge.target,
        animated: true,
        label: `Ön koşul (${edge.weight.toFixed(2)})`,
        labelStyle: { fill: "#1e3a8a", fontWeight: 600, fontSize: 10 },
        labelBgStyle: { fill: "#eff2ff", fillOpacity: 0.95 },
        labelBgPadding: [5, 2],
        labelBgBorderRadius: 4,
        style: { stroke: "#243fc7", strokeWidth: 2 },
        markerEnd: { type: MarkerType.ArrowClosed, color: "#243fc7", width: 16, height: 16 },
      });
    });

    for (let i = 0; i < ordered.length - 1; i += 1) {
      const source = ordered[i];
      const target = ordered[i + 1];
      if (explicitPairs.has(`${source}->${target}`)) continue;
      builtEdges.push({
        id: `seq-${i}`,
        source,
        target,
        style: { stroke: "#64748b", strokeWidth: 1.5, strokeDasharray: "5 4" },
        markerEnd: { type: MarkerType.ArrowClosed, color: "#64748b", width: 14, height: 14 },
      });
    }

    analysis.gaps.slice(0, 4).forEach((gap, index) => {
      const gapId = `gap-node-${index}`;
      const anchorPath =
        (gap.before_path && ordered.includes(gap.before_path) ? gap.before_path : null) ??
        (gap.after_path && ordered.includes(gap.after_path) ? gap.after_path : null);
      const anchorIndex = anchorPath ? ordered.indexOf(anchorPath) : index;
      const row = Math.floor(Math.max(0, anchorIndex) / columns);

      builtNodes.push({
        id: gapId,
        position: { x: columns * xGap + 28, y: row * yGap + 16 + index * 78 },
        sourcePosition: Position.Left,
        targetPosition: Position.Left,
        data: {
          label: (
            <div className="dag-gap-node">
              <strong>
                {gap.missing_number
                  ? `Eksik ders #${gap.missing_number}`
                  : `Eksik konu: ${gap.inferred_topic ?? "belirlenemedi"}`}
              </strong>
              <span>{gap.details}</span>
            </div>
          ),
        },
        style: {
          background: "transparent",
          border: "none",
          padding: 0,
          width: 210,
        },
      });

      if (anchorPath) {
        builtEdges.push({
          id: `gap-edge-${index}`,
          source: anchorPath,
          target: gapId,
          style: { stroke: "#b45309", strokeWidth: 1.5, strokeDasharray: "4 3" },
          markerEnd: { type: MarkerType.ArrowClosed, color: "#b45309", width: 14, height: 14 },
        });
      }
    });

    return { nodes: builtNodes, edges: builtEdges };
  }, [activePath, analysis.edges, analysis.gaps, clusterByPath, ordered]);

  const selectedPrerequisites = useMemo(() => {
    if (!activePath) return { incoming: [], outgoing: [] };
    return {
      incoming: analysis.edges.filter((edge) => edge.target === activePath),
      outgoing: analysis.edges.filter((edge) => edge.source === activePath),
    };
  }, [activePath, analysis.edges]);

  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">PEDAGOJİK SIRALAMA</div>
          <h2>
            <GitBranch size={19} /> Ders 1-2-3 akışı
          </h2>
        </div>
        <div className="dag-header-controls">
          {ordered.length > 0 && (
            <div className="dag-view-toggle" role="group" aria-label="Sıralama görünümü seçici">
              <button
                type="button"
                className={`dag-toggle-btn${viewMode === "graph" ? " active" : ""}`}
                onClick={() => setViewMode("graph")}
              >
                <Network size={14} /> Graf
              </button>
              <button
                type="button"
                className={`dag-toggle-btn${viewMode === "list" ? " active" : ""}`}
                onClick={() => setViewMode("list")}
              >
                <ListOrdered size={14} /> Liste
              </button>
            </div>
          )}
          <span className="count-chip">{ordered.length} belge</span>
        </div>
      </div>

      {ordered.length === 0 ? (
        <p className="empty-state">Sıralama için önce klasörü analiz edin.</p>
      ) : viewMode === "graph" ? (
        <div className="dag-graph-section">
          <div className="dag-flow-wrapper" role="region" aria-label="Etkileşimli ön koşul grafı">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              fitView
              fitViewOptions={{ padding: 0.16 }}
              minZoom={0.35}
              maxZoom={1.6}
              nodesDraggable={false}
              nodesConnectable={false}
              proOptions={{ hideAttribution: true }}
              onNodeClick={(_, node) => {
                if (!node.id.startsWith("gap-node-")) {
                  setSelectedPath(node.id);
                }
              }}
            >
              <Background color="#cbd5e1" gap={18} size={1} />
              <Controls showInteractive={false} />
            </ReactFlow>
          </div>
          {activePath && (
            <div className="dag-node-inspector">
              <div className="dag-inspector-header">
                <span className="sequence-number">
                  {String(ordered.indexOf(activePath) + 1).padStart(2, "0")}
                </span>
                <div className="dag-inspector-title">
                  <strong>{fileName(activePath)}</strong>
                  <span>{activePath}</span>
                </div>
                {clusterByPath.get(activePath) && (
                  <span className="count-chip">{clusterByPath.get(activePath)}</span>
                )}
                {onPreview && (
                  <button
                    type="button"
                    className="button secondary compact-btn"
                    onClick={() => onPreview(activePath)}
                  >
                    <Eye size={14} /> Hızlı Göz At
                  </button>
                )}
              </div>
              {(selectedPrerequisites.incoming.length > 0 ||
                selectedPrerequisites.outgoing.length > 0) && (
                <div className="dag-inspector-Relations">
                  {selectedPrerequisites.incoming.map((edge, idx) => (
                    <span key={`in-${idx}`} className="dag-relation-pill">
                      Ön koşul: {fileName(edge.source)} ({edge.reason})
                    </span>
                  ))}
                  {selectedPrerequisites.outgoing.map((edge, idx) => (
                    <span key={`out-${idx}`} className="dag-relation-pill">
                      Sonraki: {fileName(edge.target)} ({edge.reason})
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="sequence-list">
          {ordered.map((path, index) => (
            <div className="sequence-item" key={path}>
              <div className="sequence-number">{String(index + 1).padStart(2, "0")}</div>
              <div className="sequence-name">
                <strong>{fileName(path)}</strong>
                <span>{path}</span>
              </div>
              {index < ordered.length - 1 && <ArrowDown size={15} className="sequence-arrow" />}
            </div>
          ))}
        </div>
      )}

      {analysis.edges.length > 0 && (
        <div className="edge-summary">{analysis.edges.length} ön koşul bağlantısı çıkarıldı.</div>
      )}
      {analysis.gaps.length > 0 && (
        <div className="warning-list">
          {analysis.gaps.map((gap, index) => (
            <div className="warning-item" key={`${gap.kind}-${index}`}>
              <CircleAlert size={16} />
              <div>
                <strong>
                  {gap.missing_number
                    ? `Eksik ders: ${gap.missing_number}`
                    : `Tahmini eksik konu: ${gap.inferred_topic ?? "belirlenemedi"}`}
                </strong>
                <span>{gap.details}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
