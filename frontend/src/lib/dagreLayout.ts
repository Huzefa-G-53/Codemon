import dagre from "@dagrejs/dagre";
import { type Edge, type Node, Position } from "@xyflow/react";
import type { SkillTreeEdge, SkillTreeNode } from "@/types/skillTree";

export const SKILL_NODE_WIDTH = 276;
export const SKILL_NODE_HEIGHT = 176;

export interface ConceptSkillNodeData extends Record<string, unknown> {
  node: SkillTreeNode;
}

export function layoutSkillTree(
  nodes: SkillTreeNode[],
  edges: SkillTreeEdge[],
  direction: "TB" | "LR" = "TB",
): { nodes: Node<ConceptSkillNodeData>[]; edges: Edge[] } {
  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({
    rankdir: direction,
    nodesep: 56,
    ranksep: 110,
  });

  const nodeById = new Map(nodes.map((n) => [n.id, n]));

  for (const node of nodes) {
    graph.setNode(node.id, {
      width: SKILL_NODE_WIDTH,
      height: SKILL_NODE_HEIGHT,
    });
  }

  for (const edge of edges) {
    graph.setEdge(edge.source, edge.target);
  }

  dagre.layout(graph);

  const isHorizontal = direction === "LR";

  const flowNodes: Node<ConceptSkillNodeData>[] = nodes.map((node) => {
    const pos = graph.node(node.id);
    return {
      id: node.id,
      type: "conceptSkill",
      position: {
        x: pos.x - SKILL_NODE_WIDTH / 2,
        y: pos.y - SKILL_NODE_HEIGHT / 2,
      },
      sourcePosition: isHorizontal ? Position.Right : Position.Bottom,
      targetPosition: isHorizontal ? Position.Left : Position.Top,
      data: { node },
    };
  });

  const flowEdges: Edge[] = edges.map((edge) => {
    const targetNode = nodeById.get(edge.target);
    const isMasteredPath = edge.is_satisfied && targetNode?.status === "MASTERED";
    const isActivePath = edge.is_satisfied || targetNode?.status === "UNLOCKED";
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "default",
      animated: isActivePath && !isMasteredPath,
      style: isMasteredPath
        ? { stroke: "#15803D", strokeWidth: 2.25 }
        : isActivePath
          ? { stroke: "#4F46E5", strokeWidth: 2 }
          : { stroke: "#CBD5E1", strokeWidth: 1.5, strokeDasharray: "6 5" },
    };
  });

  return { nodes: flowNodes, edges: flowEdges };
}
