import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, MouseEvent as ReactMouseEvent } from "react";
import dagre from "dagre";
import { Button, Tooltip } from "antd";
import {
  AimOutlined,
  FullscreenExitOutlined,
  FullscreenOutlined,
  MinusOutlined,
  PlusOutlined,
  SwapOutlined,
} from "@ant-design/icons";
import { LineageGraphEdge, LineageGraphNode, LineageGraphResponse } from "../api/types";
import { PageEmpty } from "./PageEmpty";

type LayoutDirection = "LR" | "TB";

interface LineageGraphProps {
  graph: LineageGraphResponse;
  onSelectNode?: (node: LineageGraphNode) => void;
  height?: number;
  initialLayoutDirection?: LayoutDirection;
  canEdit?: boolean;
  onDeleteEdge?: (edge: LineageGraphEdge) => void;
  /** 空态说明文案；默认提示建立上下游依赖链路。 */
  emptyDescription?: string;
}

interface PositionedNode extends LineageGraphNode {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface EdgeGeometry {
  edge: LineageGraphEdge;
  d: string;
  midX: number;
  midY: number;
}

interface GraphBounds {
  minX: number;
  minY: number;
  width: number;
  height: number;
}

interface ViewState {
  x: number;
  y: number;
  k: number;
}

const TABLE_W = 216;
const TABLE_H = 74;
const PROC_W = 168;
const PROC_H = 48;
const MIN_ZOOM = 0.3;
const MAX_ZOOM = 2.2;
const FIT_PADDING = 48;
const MINIMAP_W = 168;
const MINIMAP_H = 104;
const MINIMAP_PAD = 8;
const EMPTY_OFFSETS: Record<string, { dx: number; dy: number }> = {};
const LARGE_GRAPH_NODE_THRESHOLD = 600;
const LARGE_GRAPH_MARGIN = 40;
const LARGE_GRAPH_LAYER_GAP = 72;
const LARGE_GRAPH_NODE_GAP = 24;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

/** 按两端节点的相对方位计算锚点与三次贝塞尔路径（与 react-flow 默认边一致）。 */
function buildEdgePath(
  src: PositionedNode,
  dst: PositionedNode,
): { d: string; midX: number; midY: number } {
  const scx = src.x + src.width / 2;
  const scy = src.y + src.height / 2;
  const tcx = dst.x + dst.width / 2;
  const tcy = dst.y + dst.height / 2;
  const dx = tcx - scx;
  const dy = tcy - scy;
  let p0x: number;
  let p0y: number;
  let p1x: number;
  let p1y: number;
  let c1x: number;
  let c1y: number;
  let c2x: number;
  let c2y: number;
  if (Math.abs(dx) >= Math.abs(dy)) {
    const dir = dx >= 0 ? 1 : -1;
    p0x = src.x + (dir > 0 ? src.width : 0);
    p0y = scy;
    p1x = dst.x + (dir > 0 ? 0 : dst.width);
    p1y = tcy;
    const bend = Math.max(36, Math.abs(p1x - p0x) * 0.45);
    c1x = p0x + dir * bend;
    c1y = p0y;
    c2x = p1x - dir * bend;
    c2y = p1y;
  } else {
    const dir = dy >= 0 ? 1 : -1;
    p0x = scx;
    p0y = src.y + (dir > 0 ? src.height : 0);
    p1x = tcx;
    p1y = dst.y + (dir > 0 ? 0 : dst.height);
    const bend = Math.max(36, Math.abs(p1y - p0y) * 0.45);
    c1x = p0x;
    c1y = p0y + dir * bend;
    c2x = p1x;
    c2y = p1y - dir * bend;
  }
  const d =
    `M ${round2(p0x)} ${round2(p0y)} C ${round2(c1x)} ${round2(c1y)}, ` +
    `${round2(c2x)} ${round2(c2y)}, ${round2(p1x)} ${round2(p1y)}`;
  const midX = (p0x + 3 * c1x + 3 * c2x + p1x) / 8;
  const midY = (p0y + 3 * c1y + 3 * c2y + p1y) / 8;
  return { d, midX, midY };
}

/**
 * 大图（>600 节点）的快路径分层布局：按拓扑序做最长路径分层，同层按前驱重心排序后堆叠。
 * 复杂度约 O(V+E)，4382 节点全图在毫秒级完成；小图（中心表视图）仍走 dagre 精细布局。
 */
function computeLayeredLayout(
  graph: LineageGraphResponse,
  direction: LayoutDirection,
): PositionedNode[] {
  const nodeIds: string[] = [];
  const nodeById = new Map<string, LineageGraphNode>();
  for (const n of graph.nodes) {
    nodeIds.push(n.id);
    nodeById.set(n.id, n);
  }
  nodeIds.sort();

  const succs = new Map<string, string[]>();
  const preds = new Map<string, string[]>();
  const indeg = new Map<string, number>();
  for (const id of nodeIds) {
    succs.set(id, []);
    preds.set(id, []);
    indeg.set(id, 0);
  }
  for (const e of graph.edges) {
    if (!nodeById.has(e.source) || !nodeById.has(e.target) || e.source === e.target) continue;
    const out = succs.get(e.source);
    if (!out || out.indexOf(e.target) >= 0) continue;
    out.push(e.target);
    preds.get(e.target)?.push(e.source);
    indeg.set(e.target, (indeg.get(e.target) || 0) + 1);
  }

  // Kahn 拓扑序，最长路径分层
  const layer = new Map<string, number>();
  for (const id of nodeIds) layer.set(id, 0);
  const queue: string[] = [];
  for (const id of nodeIds) {
    if ((indeg.get(id) || 0) === 0) queue.push(id);
  }
  let head = 0;
  const processed = new Set<string>();
  let maxLayer = 0;
  while (head < queue.length) {
    const cur = queue[head];
    head += 1;
    processed.add(cur);
    const curLayer = layer.get(cur) || 0;
    if (curLayer > maxLayer) maxLayer = curLayer;
    for (const nxt of succs.get(cur) || []) {
      if ((layer.get(nxt) || 0) < curLayer + 1) layer.set(nxt, curLayer + 1);
      const remain = (indeg.get(nxt) || 0) - 1;
      indeg.set(nxt, remain);
      if (remain === 0) queue.push(nxt);
    }
  }
  // 环上的节点（异常数据）统一追加到最后一层，保证图上不丢节点
  for (const id of nodeIds) {
    if (!processed.has(id)) layer.set(id, maxLayer + 1);
  }

  const byLayer = new Map<number, string[]>();
  for (const id of nodeIds) {
    const lv = layer.get(id) || 0;
    const bucket = byLayer.get(lv);
    if (bucket) bucket.push(id);
    else byLayer.set(lv, [id]);
  }
  const layerKeys = Array.from(byLayer.keys()).sort((a, b) => a - b);

  // 同层按前驱重心排序，减少连线交叉；同位置按 id 保持稳定。
  // 先算好每个节点的重心再排序，避免比较器内重复遍历前驱。
  let prevOrder = new Map<string, number>();
  for (const lv of layerKeys) {
    const members = byLayer.get(lv) || [];
    const bary = new Map<string, number>();
    for (const id of members) bary.set(id, barycenter(id, preds, prevOrder));
    members.sort((a, b) => {
      const av = bary.get(a) || 0;
      const bv = bary.get(b) || 0;
      if (av !== bv) return av - bv;
      return a < b ? -1 : a > b ? 1 : 0;
    });
    byLayer.set(lv, members);
    const order = new Map<string, number>();
    members.forEach((id, idx) => order.set(id, idx));
    prevOrder = order;
  }

  const isTB = direction === "TB";
  let mainCursor = LARGE_GRAPH_MARGIN;
  const nodes: PositionedNode[] = [];
  for (const lv of layerKeys) {
    const members = byLayer.get(lv) || [];
    let layerMain = 0;
    let crossTotal = 0;
    for (const id of members) {
      const n = nodeById.get(id);
      if (!n) continue;
      const isProc = n.node_type === "process";
      const w = isProc ? PROC_W : TABLE_W;
      const h = isProc ? PROC_H : TABLE_H;
      layerMain = Math.max(layerMain, isTB ? h : w);
      crossTotal += (isTB ? w : h) + LARGE_GRAPH_NODE_GAP;
    }
    if (members.length > 0) crossTotal -= LARGE_GRAPH_NODE_GAP;
    let crossCursor = -crossTotal / 2;
    for (const id of members) {
      const n = nodeById.get(id);
      if (!n) continue;
      const isProc = n.node_type === "process";
      const w = isProc ? PROC_W : TABLE_W;
      const h = isProc ? PROC_H : TABLE_H;
      nodes.push({
        ...n,
        x: round2(isTB ? crossCursor : mainCursor),
        y: round2(isTB ? mainCursor : crossCursor),
        width: w,
        height: h,
      });
      crossCursor += (isTB ? w : h) + LARGE_GRAPH_NODE_GAP;
    }
    mainCursor += layerMain + LARGE_GRAPH_LAYER_GAP;
  }
  return nodes;
}

function barycenter(
  id: string,
  preds: Map<string, string[]>,
  prevOrder: Map<string, number>,
): number {
  const ps = preds.get(id) || [];
  if (ps.length === 0) return 0;
  let sum = 0;
  let count = 0;
  for (const p of ps) {
    const idx = prevOrder.get(p);
    if (idx !== undefined) {
      sum += idx;
      count += 1;
    }
  }
  return count === 0 ? 0 : sum / count;
}

export function LineageGraph({
  graph,
  onSelectNode,
  height = 500,
  initialLayoutDirection = "LR",
  canEdit = false,
  onDeleteEdge,
  emptyDescription = "可点击「新增上游血缘」或「新增下游血缘」建立上下游依赖链路",
}: LineageGraphProps) {
  const arrowId = `atlas-arrow-${useId().replace(/:/g, "")}`;
  const hasNodes = graph.nodes.length > 0;

  const [layoutDirection, setLayoutDirection] = useState<LayoutDirection>(initialLayoutDirection);
  const [view, setView] = useState<ViewState>({ x: 32, y: 32, k: 1 });
  const [viewport, setViewport] = useState({ width: 0, height: 0 });
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [dragOffsets, setDragOffsets] = useState<{
    key: string;
    map: Record<string, { dx: number; dy: number }>;
  }>({ key: "", map: {} });
  const [fullscreen, setFullscreen] = useState(false);

  const shellRef = useRef<HTMLDivElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const viewRef = useRef(view);
  viewRef.current = view;
  const pendingFitRef = useRef(true);

  useEffect(() => {
    setLayoutDirection(initialLayoutDirection);
  }, [initialLayoutDirection]);

  // dagre 自动分层布局（节点位置）；边路径按节点实际位置另行计算，便于节点拖拽后跟随。
  // 大图（全量血缘）改用 O(V+E) 分层布局：dagre 在 4000+ 节点时单次 layout 需 10~36s。
  const layout = useMemo(() => {
    if (!graph.nodes.length) return { nodes: [] as PositionedNode[] };
    if (graph.nodes.length >= LARGE_GRAPH_NODE_THRESHOLD) {
      return { nodes: computeLayeredLayout(graph, layoutDirection) };
    }
    const g = new dagre.graphlib.Graph({ multigraph: true });
    g.setGraph({
      rankdir: layoutDirection,
      nodesep: layoutDirection === "TB" ? 36 : 42,
      ranksep: layoutDirection === "TB" ? 64 : 72,
      marginx: 40,
      marginy: 40,
    });
    g.setDefaultEdgeLabel(() => ({}));

    const nodeIds = new Set<string>();
    for (const n of graph.nodes) {
      nodeIds.add(n.id);
      const isProc = n.node_type === "process";
      g.setNode(n.id, { width: isProc ? PROC_W : TABLE_W, height: isProc ? PROC_H : TABLE_H });
    }
    for (const e of graph.edges) {
      if (nodeIds.has(e.source) && nodeIds.has(e.target)) {
        g.setEdge(e.source, e.target, {}, e.id);
      }
    }
    dagre.layout(g);

    const nodes: PositionedNode[] = [];
    for (const n of graph.nodes) {
      const pos = g.node(n.id);
      if (!pos) continue;
      nodes.push({
        ...n,
        x: pos.x - pos.width / 2,
        y: pos.y - pos.height / 2,
        width: pos.width,
        height: pos.height,
      });
    }
    return { nodes };
  }, [graph, layoutDirection]);

  // 图结构或布局方向变化时，节点拖拽偏移自动失效（key 不再匹配）。
  const fitKey = useMemo(
    () =>
      `${layoutDirection}:${graph.nodes.map((n) => n.id).join(",")}:${graph.edges
        .map((e) => e.id)
        .join(",")}`,
    [graph.nodes, graph.edges, layoutDirection],
  );
  const offsets = dragOffsets.key === fitKey ? dragOffsets.map : EMPTY_OFFSETS;

  const renderedNodes = useMemo(
    () =>
      layout.nodes.map((n) => {
        const off = offsets[n.id];
        return off ? { ...n, x: n.x + off.dx, y: n.y + off.dy } : n;
      }),
    [layout.nodes, offsets],
  );

  const nodeById = useMemo(() => {
    const map = new Map<string, PositionedNode>();
    for (const n of renderedNodes) map.set(n.id, n);
    return map;
  }, [renderedNodes]);

  const edgeGeometries = useMemo<EdgeGeometry[]>(() => {
    const out: EdgeGeometry[] = [];
    for (const e of graph.edges) {
      const src = nodeById.get(e.source);
      const dst = nodeById.get(e.target);
      if (!src || !dst) continue;
      out.push({ edge: e, ...buildEdgePath(src, dst) });
    }
    return out;
  }, [graph.edges, nodeById]);

  const bounds = useMemo<GraphBounds>(() => {
    if (!renderedNodes.length) return { minX: 0, minY: 0, width: 0, height: 0 };
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const n of renderedNodes) {
      minX = Math.min(minX, n.x);
      minY = Math.min(minY, n.y);
      maxX = Math.max(maxX, n.x + n.width);
      maxY = Math.max(maxY, n.y + n.height);
    }
    return { minX, minY, width: maxX - minX, height: maxY - minY };
  }, [renderedNodes]);

  const boundsRef = useRef(bounds);
  boundsRef.current = bounds;

  // 适配画布：把全部节点放入视口并居中（最大 100%）。
  const fitView = useCallback(() => {
    const el = svgRef.current;
    const b = boundsRef.current;
    if (!el || b.width <= 0 || b.height <= 0) return;
    const vw = el.clientWidth;
    const vh = el.clientHeight;
    if (vw <= 0 || vh <= 0) return;
    const k = clamp(
      Math.min((vw - FIT_PADDING * 2) / b.width, (vh - FIT_PADDING * 2) / b.height),
      MIN_ZOOM,
      1,
    );
    setView({
      k: round2(k),
      x: round2((vw - b.width * k) / 2 - b.minX * k),
      y: round2((vh - b.height * k) / 2 - b.minY * k),
    });
  }, []);

  // 以屏幕指定点为锚点缩放（滚轮与按钮共用）。
  const zoomAt = useCallback((clientX: number, clientY: number, factor: number) => {
    const el = svgRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const px = clientX - rect.left;
    const py = clientY - rect.top;
    setView((v) => {
      const k = clamp(round2(v.k * factor), MIN_ZOOM, MAX_ZOOM);
      if (k === v.k) return v;
      return {
        k,
        x: round2(px - ((px - v.x) / v.k) * k),
        y: round2(py - ((py - v.y) / v.k) * k),
      };
    });
  }, []);

  const zoomFromCenter = useCallback(
    (factor: number) => {
      const el = svgRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      zoomAt(rect.left + rect.width / 2, rect.top + rect.height / 2, factor);
    },
    [zoomAt],
  );

  // 图结构或布局方向变化/进入全屏时重新适配画布。
  useEffect(() => {
    pendingFitRef.current = true;
    const raf = window.requestAnimationFrame(() => {
      const el = svgRef.current;
      if (!el || el.clientWidth <= 0 || el.clientHeight <= 0) return;
      pendingFitRef.current = false;
      fitView();
    });
    return () => window.cancelAnimationFrame(raf);
  }, [fitKey, fullscreen, fitView]);

  // 视口尺寸（小地图视口框与缩放锚点使用 ResizeObserver，Chrome 64+）。
  // 首次拿到非零尺寸时补一次适配（覆盖 Tab 懒挂载 / 隐藏后显示的场景）。
  useEffect(() => {
    if (!hasNodes) return;
    const el = svgRef.current;
    if (!el) return;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      const width = Math.round(rect.width);
      const height = Math.round(rect.height);
      if (width > 0 && height > 0 && pendingFitRef.current) {
        pendingFitRef.current = false;
        fitView();
      }
      setViewport((prev) =>
        prev.width === width && prev.height === height ? prev : { width, height },
      );
    };
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasNodes, fitView]);

  // 滚轮缩放：React 17+ 的 onWheel 为 passive，必须原生注册并显式 passive: false。
  useEffect(() => {
    if (!hasNodes) return;
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (ev: WheelEvent) => {
      ev.preventDefault();
      zoomAt(ev.clientX, ev.clientY, ev.deltaY < 0 ? 1.12 : 1 / 1.12);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [hasNodes, zoomAt]);

  // 全屏时锁定页面滚动，并支持 Esc 退出（焦点不在画布时也生效）。
  useEffect(() => {
    if (!fullscreen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setFullscreen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [fullscreen]);

  const focusId = hoveredId ?? selectedId;
  const activeSet = useMemo(() => {
    if (hoveredEdgeId) {
      const edge = graph.edges.find((e) => e.id === hoveredEdgeId);
      if (edge) {
        return { nodes: new Set([edge.source, edge.target]), edgeIds: new Set([edge.id]) };
      }
    }
    if (!focusId) return null;
    if (!graph.nodes.some((n) => n.id === focusId)) return null;
    const nodes = new Set<string>([focusId]);
    const edgeIds = new Set<string>();
    const adj = new Map<string, Array<{ next: string; eid: string }>>();
    for (const e of graph.edges) {
      adj.set(e.source, [...(adj.get(e.source) || []), { next: e.target, eid: e.id }]);
      adj.set(e.target, [...(adj.get(e.target) || []), { next: e.source, eid: e.id }]);
    }
    const stack: string[] = [focusId];
    const seen = new Set<string>([focusId]);
    while (stack.length > 0) {
      const cur = stack.pop() as string;
      for (const step of adj.get(cur) || []) {
        edgeIds.add(step.eid);
        nodes.add(step.next);
        if (!seen.has(step.next)) {
          seen.add(step.next);
          stack.push(step.next);
        }
      }
    }
    return { nodes, edgeIds };
  }, [focusId, hoveredEdgeId, graph.edges, graph.nodes]);

  const handleCanvasMouseDown = (ev: ReactMouseEvent<SVGSVGElement>) => {
    if (ev.button !== 0) return;
    const start = viewRef.current;
    const originX = ev.clientX;
    const originY = ev.clientY;
    let moved = false;
    const onMove = (me: MouseEvent) => {
      const dx = me.clientX - originX;
      const dy = me.clientY - originY;
      if (!moved && Math.abs(dx) + Math.abs(dy) > 2) moved = true;
      if (!moved) return;
      setView((v) => ({ ...v, x: start.x + dx, y: start.y + dy }));
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      if (!moved) setSelectedId(null);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const handleNodeMouseDown = (ev: ReactMouseEvent<SVGGElement>, node: PositionedNode) => {
    if (ev.button !== 0) return;
    ev.stopPropagation();
    const originX = ev.clientX;
    const originY = ev.clientY;
    const base = offsets[node.id] || { dx: 0, dy: 0 };
    let moved = false;
    const onMove = (me: MouseEvent) => {
      const dx = me.clientX - originX;
      const dy = me.clientY - originY;
      if (!moved && Math.abs(dx) + Math.abs(dy) > 3) moved = true;
      if (!moved) return;
      const k = viewRef.current.k || 1;
      setDragOffsets((prev) => {
        const current = prev.key === fitKey ? prev.map : {};
        return {
          key: fitKey,
          map: { ...current, [node.id]: { dx: base.dx + dx / k, dy: base.dy + dy / k } },
        };
      });
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      setSelectedId(node.id);
      if (!moved) onSelectNode?.(node);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const handleKeyDown = (ev: ReactKeyboardEvent<SVGSVGElement>) => {
    if (ev.key === "Escape") {
      if (fullscreen) setFullscreen(false);
      else setSelectedId(null);
      return;
    }
    if (ev.key === "+" || ev.key === "=") {
      ev.preventDefault();
      zoomFromCenter(1.15);
    } else if (ev.key === "-") {
      ev.preventDefault();
      zoomFromCenter(1 / 1.15);
    } else if (ev.key === "0") {
      ev.preventDefault();
      fitView();
    }
  };

  const minimap = useMemo(() => {
    if (!bounds.width || !bounds.height || viewport.width <= 0 || viewport.height <= 0) {
      return null;
    }
    const scale = Math.min(
      MINIMAP_W / (bounds.width + MINIMAP_PAD * 2),
      MINIMAP_H / (bounds.height + MINIMAP_PAD * 2),
    );
    const ox = (MINIMAP_W - bounds.width * scale) / 2;
    const oy = (MINIMAP_H - bounds.height * scale) / 2;
    return {
      scale,
      ox,
      oy,
      vx: -view.x / view.k,
      vy: -view.y / view.k,
      vw: viewport.width / view.k,
      vh: viewport.height / view.k,
    };
  }, [bounds, view, viewport]);

  const handleMinimapMouseDown = (ev: ReactMouseEvent<SVGSVGElement>) => {
    if (!minimap) return;
    ev.preventDefault();
    ev.stopPropagation();
    const rect = ev.currentTarget.getBoundingClientRect();
    const scale = minimap.scale;
    const ox = minimap.ox;
    const oy = minimap.oy;
    const moveTo = (clientX: number, clientY: number) => {
      const shell = shellRef.current;
      if (!shell) return;
      const b = boundsRef.current;
      const worldX = (clientX - rect.left - ox) / scale + b.minX;
      const worldY = (clientY - rect.top - oy) / scale + b.minY;
      const vw = shell.clientWidth;
      const vh = shell.clientHeight;
      setView((v) => ({
        ...v,
        x: round2(vw / 2 - worldX * v.k),
        y: round2(vh / 2 - worldY * v.k),
      }));
    };
    moveTo(ev.clientX, ev.clientY);
    const onMove = (me: MouseEvent) => moveTo(me.clientX, me.clientY);
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  if (!hasNodes) {
    return (
      <div className="lineage-graph-shell">
        <PageEmpty title="暂无血缘关系" description={emptyDescription} />
      </div>
    );
  }

  const shellClass = fullscreen
    ? "lineage-graph-shell lineage-graph-shell-fullscreen"
    : "lineage-graph-shell";

  return (
    <div className={shellClass} ref={shellRef}>
      <div className="lineage-toolbar">
        <Tooltip title="缩小（-）">
          <Button size="small" icon={<MinusOutlined />} onClick={() => zoomFromCenter(1 / 1.2)} />
        </Tooltip>
        <span className="lineage-zoom-value">{Math.round(view.k * 100)}%</span>
        <Tooltip title="放大（+）">
          <Button size="small" icon={<PlusOutlined />} onClick={() => zoomFromCenter(1.2)} />
        </Tooltip>
        <span className="lineage-toolbar-sep" />
        <Tooltip title="适配画布（0）">
          <Button size="small" icon={<AimOutlined />} onClick={fitView} />
        </Tooltip>
        <Tooltip title={layoutDirection === "LR" ? "切换为纵向布局" : "切换为横向布局"}>
          <Button
            size="small"
            icon={<SwapOutlined />}
            onClick={() => setLayoutDirection((d) => (d === "LR" ? "TB" : "LR"))}
          />
        </Tooltip>
        <Tooltip title={fullscreen ? "退出全屏（Esc）" : "全屏查看"}>
          <Button
            size="small"
            icon={fullscreen ? <FullscreenExitOutlined /> : <FullscreenOutlined />}
            onClick={() => setFullscreen((f) => !f)}
          />
        </Tooltip>
      </div>

      <div className="lineage-legend">
        <span className="lineage-legend-item">
          <span className="lineage-dot lineage-dot-table" />
          <span>数据表 / 视图</span>
        </span>
        <span className="lineage-legend-item">
          <span className="lineage-dot lineage-dot-process" />
          <span>血缘任务 (Process)</span>
        </span>
        <span>悬停高亮上下游 · 拖拽平移 / 拖动节点 · 滚轮缩放</span>
        {canEdit && onDeleteEdge ? <span>悬停连线可删除</span> : null}
      </div>

      {minimap ? (
        <div className="lineage-minimap">
          <svg
            className="lineage-minimap-svg"
            viewBox={`0 0 ${MINIMAP_W} ${MINIMAP_H}`}
            onMouseDown={handleMinimapMouseDown}
          >
            {renderedNodes.map((n) => (
              <rect
                key={n.id}
                x={(n.x - bounds.minX) * minimap.scale + minimap.ox}
                y={(n.y - bounds.minY) * minimap.scale + minimap.oy}
                width={Math.max(2, n.width * minimap.scale)}
                height={Math.max(2, n.height * minimap.scale)}
                rx={1.5}
                className={
                  n.node_type === "process"
                    ? "lineage-minimap-node-process"
                    : n.is_center
                      ? "lineage-minimap-node-center"
                      : "lineage-minimap-node"
                }
              />
            ))}
            <rect
              x={(minimap.vx - bounds.minX) * minimap.scale + minimap.ox}
              y={(minimap.vy - bounds.minY) * minimap.scale + minimap.oy}
              width={Math.max(4, minimap.vw * minimap.scale)}
              height={Math.max(4, minimap.vh * minimap.scale)}
              className="lineage-minimap-viewport"
            />
          </svg>
        </div>
      ) : null}

      <svg
        ref={svgRef}
        className={fullscreen ? "lineage-svg lineage-svg-fullscreen" : "lineage-svg"}
        style={fullscreen ? undefined : { height }}
        tabIndex={0}
        aria-label="表级血缘关系图"
        onMouseDown={handleCanvasMouseDown}
        onKeyDown={handleKeyDown}
      >
        <defs>
          <marker
            id={arrowId}
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="currentColor" />
          </marker>
        </defs>
        <g transform={`translate(${view.x}, ${view.y}) scale(${view.k})`}>
          {edgeGeometries.map(({ edge, d, midX, midY }) => {
            const isActive = !!activeSet?.edgeIds.has(edge.id);
            const isDim = !!activeSet && !isActive;
            const cls = [
              "lineage-edge-path",
              isActive ? "lineage-edge-active" : "",
              isDim ? "lineage-edge-dim" : "",
            ]
              .filter(Boolean)
              .join(" ");
            const showDelete = canEdit && !!onDeleteEdge && hoveredEdgeId === edge.id;
            return (
              <g
                key={edge.id}
                className="lineage-edge-group"
                onMouseEnter={() => setHoveredEdgeId(edge.id)}
                onMouseLeave={() => setHoveredEdgeId(null)}
                onMouseDown={(ev) => ev.stopPropagation()}
              >
                <path d={d} className="lineage-edge-hit" />
                <path d={d} className={cls} markerEnd={`url(#${arrowId})`} />
                {showDelete ? (
                  <g
                    className="lineage-edge-delete"
                    transform={`translate(${round2(midX)}, ${round2(midY)})`}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      onDeleteEdge?.(edge);
                    }}
                  >
                    <title>删除该血缘连线</title>
                    <circle r={9} className="lineage-edge-delete-bg" />
                    <path
                      d="M -3.2 -3.2 L 3.2 3.2 M 3.2 -3.2 L -3.2 3.2"
                      className="lineage-edge-delete-x"
                    />
                  </g>
                ) : null}
              </g>
            );
          })}

          {renderedNodes.map((n) => {
            const isProc = n.node_type === "process";
            const isDim = !!activeSet && !activeSet.nodes.has(n.id);
            const isSelected = selectedId === n.id;
            const cls = ["lineage-node-group", isDim ? "lineage-node-dim" : ""]
              .filter(Boolean)
              .join(" ");
            const tip = [
              n.label,
              n.subtitle,
              n.owner ? `负责人：${n.owner}` : "",
              n.tags.length > 0 ? `标签：${n.tags.map((tg) => tg.name).join("、")}` : "",
            ]
              .filter(Boolean)
              .join("\n");
            return (
              <g
                key={n.id}
                className={cls}
                transform={`translate(${n.x}, ${n.y})`}
                onMouseEnter={() => setHoveredId(n.id)}
                onMouseLeave={() => setHoveredId(null)}
                onMouseDown={(ev) => handleNodeMouseDown(ev, n)}
              >
                <title>{tip}</title>
                {isSelected ? (
                  <rect
                    x={-4}
                    y={-4}
                    width={n.width + 8}
                    height={n.height + 8}
                    rx={isProc ? 28 : 12}
                    className="lineage-node-ring"
                  />
                ) : null}
                <rect
                  width={n.width}
                  height={n.height}
                  rx={isProc ? 24 : 8}
                  ry={isProc ? 24 : 8}
                  className={n.is_center ? "lineage-node-center" : "lineage-node-rect"}
                />
                {!isProc ? (
                  <rect
                    x={0}
                    y={0}
                    width={5}
                    height={n.height}
                    rx={4}
                    className="lineage-node-accent-table"
                  />
                ) : (
                  <circle cx={18} cy={n.height / 2} r={5} className="lineage-node-accent-process" />
                )}
                <text x={isProc ? 30 : 14} y={isProc ? 21 : 25} className="lineage-node-title">
                  {truncate(n.label, 22)}
                </text>
                <text x={isProc ? 30 : 14} y={isProc ? 37 : 43} className="lineage-node-sub">
                  {truncate(n.subtitle, 26)}
                </text>
                {!isProc && n.tags && n.tags.length > 0 ? (
                  <g transform="translate(14, 51)">
                    {n.tags.slice(0, 2).map((tg, idx) => (
                      <g key={`${tg.name}-${idx}`} transform={`translate(${idx * 68}, 0)`}>
                        <rect width={62} height={16} rx={8} className="lineage-node-tag-pill" />
                        <text x={6} y={11.5} className="lineage-node-tag-text">
                          {truncate(tg.name, 6)}
                        </text>
                      </g>
                    ))}
                  </g>
                ) : null}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
