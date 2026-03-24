import { Background, MarkerType, Position, ReactFlow } from '@xyflow/react';
import dagre from 'dagre';

const buildCteGraphElements = (ctes: any[] = [], finalSelectDependencies: string[] = []) => {
  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({ rankdir: 'LR', nodesep: 36, ranksep: 88, marginx: 16, marginy: 16 });

  const items = (ctes || []).map((item: any) => ({
    id: String(item?.name || '').trim(),
    dependencies: (item?.dependencies || []).map((value: string) => String(value || '').trim()).filter(Boolean),
    lineCount: Number(item?.line_count || 0),
  })).filter((item) => item.id);

  items.forEach((item) => {
    graph.setNode(item.id, { width: 240, height: 72 });
  });

  const finalSelectId = 'FINAL SELECT';
  if (finalSelectDependencies.length) {
    graph.setNode(finalSelectId, { width: 240, height: 72 });
  }

  items.forEach((item) => {
    item.dependencies.forEach((dependency: string) => {
      if (graph.hasNode(dependency)) {
        graph.setEdge(dependency, item.id);
      }
    });
  });

  finalSelectDependencies.forEach((dependency) => {
    if (graph.hasNode(dependency) && graph.hasNode(finalSelectId)) {
      graph.setEdge(dependency, finalSelectId);
    }
  });

  dagre.layout(graph);

  const nodes = items.map((item) => {
    const node = graph.node(item.id);
    return {
      id: item.id,
      position: { x: node?.x ? node.x - 120 : 0, y: node?.y ? node.y - 36 : 0 },
      data: {
        label: (
          <div>
            <div className="text-[12px] font-black text-[#7F3143]">{item.id}</div>
            <div className="text-[10px] text-gray-500 mt-1">
              {item.dependencies.length ? `${item.dependencies.length} upstream dependenc${item.dependencies.length === 1 ? 'y' : 'ies'}` : 'Root CTE'}
            </div>
            <div className="text-[10px] text-gray-400 mt-1">{item.lineCount} lines</div>
          </div>
        ),
      },
      type: 'default',
      draggable: false,
      selectable: false,
      style: {
        width: 240,
        borderRadius: 14,
        border: '1px solid #F3C9D1',
        background: '#FFF7FA',
        color: '#1A1A2E',
        boxShadow: '0 1px 3px rgba(0, 0, 0, 0.06)',
        fontSize: 12,
        fontWeight: 700,
        padding: 12,
      },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
    };
  });

  if (finalSelectDependencies.length) {
    const node = graph.node(finalSelectId);
    nodes.push({
      id: finalSelectId,
      position: { x: node?.x ? node.x - 120 : 0, y: node?.y ? node.y - 36 : 0 },
      data: {
        label: (
          <div>
            <div className="text-[12px] font-black text-white">{finalSelectId}</div>
            <div className="text-[10px] text-white/80 mt-1">
              {finalSelectDependencies.length} final input{finalSelectDependencies.length === 1 ? '' : 's'}
            </div>
          </div>
        ),
      },
      type: 'default',
      draggable: false,
      selectable: false,
      style: {
        width: 240,
        borderRadius: 14,
        border: '1px solid #B5485D',
        background: '#B5485D',
        color: '#FFFFFF',
        boxShadow: '0 1px 3px rgba(0, 0, 0, 0.06)',
        fontSize: 12,
        fontWeight: 700,
        padding: 12,
      },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
    });
  }

  const edges = [];
  for (const item of items) {
    for (const dependency of item.dependencies) {
      if (!graph.hasNode(dependency)) continue;
      edges.push({
        id: `${dependency}->${item.id}`,
        source: dependency,
        target: item.id,
        animated: false,
        selectable: false,
        markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: '#B5485D' },
        style: { stroke: '#B5485D', strokeWidth: 1.5 },
      });
    }
  }

  for (const dependency of finalSelectDependencies) {
    if (!graph.hasNode(dependency) || !graph.hasNode(finalSelectId)) continue;
    edges.push({
      id: `${dependency}->${finalSelectId}`,
      source: dependency,
      target: finalSelectId,
      animated: false,
      selectable: false,
      markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: '#B5485D' },
      style: { stroke: '#B5485D', strokeWidth: 1.5 },
    });
  }

  return { nodes, edges };
};

export default function CteLineageGraph({
  ctes,
  finalSelectDependencies,
}: {
  ctes: any[];
  finalSelectDependencies: string[];
}) {
  const elements = buildCteGraphElements(ctes, finalSelectDependencies);
  return (
    <ReactFlow
      nodes={elements.nodes}
      edges={elements.edges}
      fitView
      fitViewOptions={{ padding: 0.18 }}
      nodesDraggable={false}
      nodesConnectable={false}
      elementsSelectable={false}
      zoomOnDoubleClick={false}
      attributionPosition="bottom-left"
      proOptions={{ hideAttribution: true }}
    >
      <Background color="#F6D9DF" gap={18} size={1} />
    </ReactFlow>
  );
}
