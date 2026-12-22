import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent } from "react";
import { Drawer, Form, Input, Modal, Select, Tag } from "antd";
import {
  ArrowLeftOutlined,
  BookOutlined,
  CheckCircleOutlined,
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  EllipsisOutlined,
  HistoryOutlined,
  LinkOutlined,
  LockOutlined,
  PlusOutlined,
  SearchOutlined,
  StarFilled,
  StarOutlined,
  StopOutlined,
  TagsOutlined,
  UndoOutlined,
} from "@ant-design/icons";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { fetchAuditLogs } from "../api/audit";
import {
  createColumn,
  deleteColumn,
  deleteTable,
  fetchTableDetail,
  fetchTables,
  updateColumn,
  updateTable,
} from "../api/catalog";
import {
  attachTag,
  blockPropagation,
  detachTag,
  fetchClassifications,
  unblockPropagation,
  updateTagAttachment,
} from "../api/classification";
import { fetchGlossaryTerms, linkTerm, unlinkTerm } from "../api/glossary";
import { createProcess, deleteEdge, fetchLineageGraph, fetchProcess } from "../api/lineage";
import {
  AuditLogRead,
  ClassificationRead,
  ColumnRead,
  EffectiveTagRead,
  GlossaryTermBrief,
  GlossaryTermRead,
  LineageGraphEdge,
  LineageGraphNode,
  LineageGraphResponse,
  LineageProcessRead,
  TableDetailRead,
} from "../api/types";
import { toggleFavorite } from "../api/workspace";
import { useAccess } from "../app/accessContextValue";
import { AuditChangeList } from "../components/AuditChangeList";
import { EntityModal } from "../components/EntityModal";
import { ExpandableText } from "../components/ExpandableText";
import { SwitchField } from "../components/SwitchField";
import { LineageGraph } from "../components/LineageGraph";
import { PageLoading } from "../components/Loading";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import {
  AUDIT_ACTION_LABELS,
  PROCESS_TYPE_LABELS,
  TABLE_TYPE_LABELS,
  actionTone,
  toLabelOptions,
} from "../utils/metaOptions";

type DetailTab = "schema" | "lineage" | "tags" | "terms" | "props" | "audit";
type ColumnFilter = "all" | "pk" | "annotated";

const DETAIL_TAB_KEYS: DetailTab[] = ["schema", "lineage", "tags", "terms", "props", "audit"];
const DETAIL_TABS: Array<{ key: DetailTab; label: string }> = [
  { key: "schema", label: "字段结构" },
  { key: "lineage", label: "数据血缘" },
  { key: "tags", label: "标签与传播" },
  { key: "terms", label: "业务术语" },
  { key: "props", label: "扩展属性与 DDL" },
  { key: "audit", label: "变更审计" },
];
const TOPBAR_HEIGHT = 56;
const EMPTY_DDL = "-- 暂无 DDL 快照 --";
const GOV_TAG_LIMIT = 8;
// 字段行闪烁 0.6s × 3 次，兜底定时略长于动画总时长
const FIELD_FLASH_TOTAL_MS = 1900;
const LINEAGE_DIRECTION_OPTIONS: Array<{
  value: "both" | "upstream" | "downstream";
  label: string;
}> = [
  { value: "both", label: "双向" },
  { value: "upstream", label: "仅看上游" },
  { value: "downstream", label: "仅看下游" },
];

function isDetailTab(value: string | null): value is DetailTab {
  return value !== null && (DETAIL_TAB_KEYS as string[]).includes(value);
}

function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState<boolean>(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia(query).matches
      : false,
  );

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(query);
    const handleChange = () => setMatches(mql.matches);
    handleChange();
    if (typeof mql.addEventListener === "function") {
      mql.addEventListener("change", handleChange);
    } else {
      mql.addListener(handleChange);
    }
    return () => {
      if (typeof mql.removeEventListener === "function") {
        mql.removeEventListener("change", handleChange);
      } else {
        mql.removeListener(handleChange);
      }
    };
  }, [query]);

  return matches;
}

function formatAttrValue(value: unknown): string {
  if (typeof value === "object" && value !== null) return JSON.stringify(value);
  return String(value);
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // 降级到 execCommand 方案
    }
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.top = "0";
    ta.style.left = "0";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

/** 传播路径：超过 3 步时首尾折叠，可展开完整链路 */
function TagPropagationPath({ path }: { path: string[] }) {
  const [expanded, setExpanded] = useState(false);
  if (!path || path.length === 0) return null;
  const longPath = path.length > 3;
  const collapsed = longPath ? `${path[0]} → … → ${path[path.length - 1]}` : path.join(" → ");

  return (
    <>
      <div className="td-path">
        传播路径：<span className="td-path-text">{collapsed}</span>
        {longPath ? (
          <button
            type="button"
            className="td-link-btn"
            aria-expanded={expanded}
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? "收起完整路径" : `展开完整路径（${path.length} 步）`}
          </button>
        ) : null}
      </div>
      {longPath && expanded ? <div className="td-path-full">{path.join(" → ")}</div> : null}
    </>
  );
}

export function TableDetailPage() {
  const { id } = useParams<{ id: string }>();
  const tableId = Number(id);
  const navigate = useNavigate();
  const { canEdit } = useAccess();
  const msg = useMessageApi();
  const [searchParams, setSearchParams] = useSearchParams();
  const isCompact = useMediaQuery("(max-width: 900px)");
  const isMobile = useMediaQuery("(max-width: 768px)");

  const [detail, setDetail] = useState<TableDetailRead | null>(null);
  const [loading, setLoading] = useState(true);

  const [allTags, setAllTags] = useState<ClassificationRead[]>([]);
  const [allTerms, setAllTerms] = useState<GlossaryTermRead[]>([]);
  const [graph, setGraph] = useState<LineageGraphResponse>({ nodes: [], edges: [] });
  const [lineageDirection, setLineageDirection] = useState<"both" | "upstream" | "downstream">(
    "both",
  );
  const [lineageDepth, setLineageDepth] = useState<number>(3);
  const [audits, setAudits] = useState<AuditLogRead[]>([]);

  const [colQuery, setColQuery] = useState("");
  const [colFilter, setColFilter] = useState<ColumnFilter>("all");
  const [flashColumnId, setFlashColumnId] = useState<number | null>(null);
  const [moreOpen, setMoreOpen] = useState(false);
  const [pendingKeys, setPendingKeys] = useState<Record<string, boolean>>({});
  const pendingRef = useRef<Record<string, boolean>>({});
  const flashColumnTimerRef = useRef<number | null>(null);
  const lastFlashColumnKeyRef = useRef("");

  // 弹窗状态
  const [editTableOpen, setEditTableOpen] = useState(false);
  const [colModalOpen, setColModalOpen] = useState(false);
  const [editingCol, setEditingCol] = useState<ColumnRead | null>(null);
  const [tagModalOpen, setTagModalOpen] = useState(false);
  const [tagTarget, setTagTarget] = useState<{
    type: "table" | "column";
    id: number;
    name: string;
  }>({ type: "table", id: tableId, name: "" });
  const [termModalOpen, setTermModalOpen] = useState(false);
  const [blockTarget, setBlockTarget] = useState<EffectiveTagRead | null>(null);
  const [lineageModalOpen, setLineageModalOpen] = useState(false);
  const [lineageMode, setLineageMode] = useState<"upstream" | "downstream">("downstream");
  const [lineageTableOptions, setLineageTableOptions] = useState<
    Array<{ value: number; label: string }>
  >([]);
  const [processDrawerOpen, setProcessDrawerOpen] = useState(false);
  const [processDetail, setProcessDetail] = useState<LineageProcessRead | null>(null);
  const [processLoading, setProcessLoading] = useState(false);

  const [tblForm] = Form.useForm();
  const [colForm] = Form.useForm();
  const [tagForm] = Form.useForm();
  const [termForm] = Form.useForm();
  const [blockForm] = Form.useForm();
  const [lineageForm] = Form.useForm();

  const moreRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const navRef = useRef<HTMLDivElement>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const graphWrapRef = useRef<HTMLDivElement>(null);
  const graphLoadedRef = useRef(false);
  const tableSearchTimerRef = useRef<number | null>(null);
  const tableSearchSeqRef = useRef(0);
  const processSeqRef = useRef(0);

  const rawTab = searchParams.get("tab");
  const activeTab: DetailTab = isDetailTab(rawTab) ? rawTab : "schema";
  const rawColumnId = searchParams.get("column_id");
  const targetColumnId = rawColumnId && /^\d+$/.test(rawColumnId) ? Number(rawColumnId) : null;

  const setActiveTab = useCallback(
    (tab: DetailTab) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (tab === "schema") next.delete("tab");
          else next.set("tab", tab);
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const goToTab = useCallback(
    (tab: DetailTab) => {
      setActiveTab(tab);
      const card = cardRef.current;
      if (card && card.getBoundingClientRect().top < TOPBAR_HEIGHT) {
        const top = window.scrollY + card.getBoundingClientRect().top - TOPBAR_HEIGHT;
        window.scrollTo({ top: Math.max(0, top) });
      }
    },
    [setActiveTab],
  );

  // 同一错误文案在 1.5s 内只提示一次：4 个侧栏请求并发失败时不刷屏。
  const lastErrorRef = useRef<{ text: string; at: number }>({ text: "", at: 0 });
  const reportError = useCallback(
    (err: unknown) => {
      const text = getErrorMessage(err);
      const now = Date.now();
      if (lastErrorRef.current.text === text && now - lastErrorRef.current.at < 1500) return;
      lastErrorRef.current = { text, at: now };
      msg.error(text);
    },
    [msg],
  );

  const loadDetail = useCallback(async () => {
    if (!tableId) return;
    setLoading(true);
    try {
      const data = await fetchTableDetail(tableId);
      setDetail(data);
    } catch (err) {
      reportError(err);
    } finally {
      setLoading(false);
    }
  }, [tableId, reportError]);

  // 侧栏数据拆成独立请求：任一接口失败只影响自身，不再 Promise.all 全有全无拖垮整组。
  const loadClassifications = useCallback(async () => {
    if (!tableId) return;
    try {
      setAllTags(await fetchClassifications());
    } catch (err) {
      reportError(err);
    }
  }, [tableId, reportError]);

  const loadTerms = useCallback(async () => {
    if (!tableId) return;
    try {
      setAllTerms(await fetchGlossaryTerms());
    } catch (err) {
      reportError(err);
    }
  }, [tableId, reportError]);

  const loadLineage = useCallback(async () => {
    if (!tableId) return;
    try {
      setGraph(
        await fetchLineageGraph({
          table_id: tableId,
          direction: lineageDirection,
          depth: lineageDepth,
        }),
      );
      graphLoadedRef.current = true;
    } catch (err) {
      reportError(err);
    }
  }, [tableId, lineageDirection, lineageDepth, reportError]);

  // 新增血缘时的表候选：万表库不能一次性拉全量，改为远程搜索（250ms 防抖）并丢弃过期响应。
  const searchLineageTables = useCallback(async (keyword: string) => {
    const seq = tableSearchSeqRef.current + 1;
    tableSearchSeqRef.current = seq;
    try {
      const res = await fetchTables({
        page: 1,
        page_size: 30,
        keyword: keyword.trim() || undefined,
      });
      if (seq !== tableSearchSeqRef.current) return;
      setLineageTableOptions(
        res.items.map((t) => ({ value: t.id, label: `${t.database_name}.${t.name}` })),
      );
    } catch {
      // 搜索失败保留上一次候选项，不打断表单输入
    }
  }, []);

  const handleLineageTableSearch = useCallback(
    (keyword: string) => {
      if (tableSearchTimerRef.current) window.clearTimeout(tableSearchTimerRef.current);
      tableSearchTimerRef.current = window.setTimeout(() => {
        void searchLineageTables(keyword);
      }, 250);
    },
    [searchLineageTables],
  );

  useEffect(
    () => () => {
      if (tableSearchTimerRef.current) window.clearTimeout(tableSearchTimerRef.current);
    },
    [],
  );

  const loadAudits = useCallback(async () => {
    if (!tableId) return;
    try {
      setAudits(
        (await fetchAuditLogs({ entity_type: "table", entity_id: tableId, page_size: 30 })).items,
      );
    } catch (err) {
      reportError(err);
    }
  }, [tableId, reportError]);

  useEffect(() => {
    void loadDetail();
    void loadClassifications();
    void loadTerms();
    void loadAudits();
  }, [loadDetail, loadClassifications, loadTerms, loadAudits]);

  // 血缘图仅在真正打开「数据血缘」模块时加载，避免首屏为未查看的模块付费。
  useEffect(() => {
    if (activeTab === "lineage") void loadLineage();
  }, [activeTab, loadLineage]);

  // 标签挂载/屏蔽/传播开关变更后，仅当血缘图已加载过才刷新图节点标签。
  const reloadLineageIfLoaded = useCallback(() => {
    if (graphLoadedRef.current) void loadLineage();
  }, [loadLineage]);

  // 切换资产时重置本页交互状态
  useEffect(() => {
    setColQuery("");
    setColFilter("all");
    setMoreOpen(false);
    pendingRef.current = {};
    setPendingKeys({});
    graphLoadedRef.current = false;
    setGraph({ nodes: [], edges: [] });
    setLineageDirection("both");
    setLineageDepth(3);
    processSeqRef.current += 1;
    setProcessDrawerOpen(false);
    setProcessDetail(null);
    if (flashColumnTimerRef.current) window.clearTimeout(flashColumnTimerRef.current);
    flashColumnTimerRef.current = null;
    lastFlashColumnKeyRef.current = "";
    setFlashColumnId(null);
  }, [tableId]);

  // 全局搜索点击字段结果进入：清空字段筛选后对目标字段行闪烁三次（仅首次进入触发）
  useEffect(() => {
    if (!detail || targetColumnId === null || activeTab !== "schema") return;
    if (!detail.columns.some((c) => c.id === targetColumnId)) return;
    const key = `${detail.id}:${targetColumnId}`;
    if (lastFlashColumnKeyRef.current === key) return;
    lastFlashColumnKeyRef.current = key;
    setColQuery("");
    setColFilter("all");
    setFlashColumnId(targetColumnId);
    if (flashColumnTimerRef.current) window.clearTimeout(flashColumnTimerRef.current);
    flashColumnTimerRef.current = window.setTimeout(() => {
      flashColumnTimerRef.current = null;
      setFlashColumnId(null);
    }, FIELD_FLASH_TOTAL_MS);
  }, [detail, targetColumnId, activeTab]);

  // 目标字段行渲染后滚入可视区，配合闪烁吸引注意
  useEffect(() => {
    if (flashColumnId === null || activeTab !== "schema") return;
    const row = document.getElementById(`td-field-${flashColumnId}`);
    if (row) row.scrollIntoView({ behavior: "auto", block: "center" });
  }, [flashColumnId, activeTab, detail, isCompact, colQuery, colFilter]);

  useEffect(
    () => () => {
      if (flashColumnTimerRef.current) window.clearTimeout(flashColumnTimerRef.current);
    },
    [],
  );

  // 非法 tab 参数回退到默认模块并清理 URL
  useEffect(() => {
    if (rawTab && !isDetailTab(rawTab)) {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.delete("tab");
          return next;
        },
        { replace: true },
      );
    }
  }, [rawTab, setSearchParams]);

  // 更多菜单：点击外部 / Esc 关闭
  useEffect(() => {
    if (!moreOpen) return;
    const onDocMouseDown = (ev: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(ev.target as Node)) {
        setMoreOpen(false);
      }
    };
    const onDocKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setMoreOpen(false);
    };
    document.addEventListener("mousedown", onDocMouseDown);
    document.addEventListener("keydown", onDocKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocMouseDown);
      document.removeEventListener("keydown", onDocKeyDown);
    };
  }, [moreOpen]);

  // 移动端：当前模块自动滚入导航可视区中间
  useEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const btn = tabRefs.current[activeTab];
    if (!btn) return;
    if (nav.scrollWidth > nav.clientWidth) {
      const left = btn.offsetLeft - (nav.clientWidth - btn.offsetWidth) / 2;
      nav.scrollLeft = Math.max(0, left);
    }
  }, [activeTab, detail]);

  // 窄屏血缘画布可横向平移，进入时定位到当前表
  useEffect(() => {
    if (activeTab !== "lineage" || !isCompact) return;
    let cancelled = false;
    const centerOnCurrentTable = () => {
      if (cancelled) return;
      const wrap = graphWrapRef.current;
      if (!wrap) return;
      const node = wrap.querySelector(".lineage-node-center");
      if (!node) return;
      const wrapRect = wrap.getBoundingClientRect();
      const nodeRect = node.getBoundingClientRect();
      if (nodeRect.width === 0 && nodeRect.height === 0) return;
      const delta = nodeRect.left + nodeRect.width / 2 - (wrapRect.left + wrap.clientWidth / 2);
      wrap.scrollLeft = Math.max(0, wrap.scrollLeft + delta);
    };
    const timer = window.setTimeout(centerOnCurrentTable, 180);
    const raf = window.requestAnimationFrame(() => {
      window.requestAnimationFrame(centerOnCurrentTable);
    });
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      window.cancelAnimationFrame(raf);
    };
  }, [activeTab, graph, isCompact, isMobile]);

  if (loading && !detail) return <PageLoading />;
  if (!detail) {
    return (
      <div className="td-page">
        <button type="button" className="td-btn" onClick={() => navigate("/catalog")}>
          <ArrowLeftOutlined />
          <span>返回目录</span>
        </button>
      </div>
    );
  }

  const pkCount = detail.columns.filter((c) => c.is_primary_key).length;
  const annotatedCount = detail.columns.filter(
    (c) => c.tags.length > 0 || c.terms.length > 0,
  ).length;
  const totalColumns = detail.columns.length;
  const keyword = colQuery.trim().toLowerCase();
  const isFiltering = keyword !== "" || colFilter !== "all";
  const filteredColumns = detail.columns.filter((c) => {
    if (colFilter === "pk" && !c.is_primary_key) return false;
    if (colFilter === "annotated" && c.tags.length === 0 && c.terms.length === 0) return false;
    if (!keyword) return true;
    return [c.name, c.comment, c.data_type, c.description].some((v) =>
      (v || "").toLowerCase().includes(keyword),
    );
  });

  const directTags = detail.tags.filter((t) => t.source === "direct");
  const inheritedTags = detail.tags
    .filter((t) => t.source !== "direct")
    .sort((a, b) => Number(a.blocked) - Number(b.blocked));
  const directCount = directTags.length;
  const inheritedCount = inheritedTags.length;
  const blockedCount = detail.tags.filter((t) => t.blocked).length;

  const summaryTags = [...detail.tags].sort((a, b) => {
    const rank = (t: EffectiveTagRead) => (t.source === "direct" ? 0 : t.blocked ? 2 : 1);
    return rank(a) - rank(b);
  });
  const govVisibleTags =
    summaryTags.length > GOV_TAG_LIMIT ? summaryTags.slice(0, GOV_TAG_LIMIT - 1) : summaryTags;
  const govMoreCount =
    summaryTags.length > GOV_TAG_LIMIT ? summaryTags.length - (GOV_TAG_LIMIT - 1) : 0;

  const customAttrs = Object.entries(detail.custom_attributes || {});
  const tabCounts: Partial<Record<DetailTab, number>> = {
    schema: totalColumns,
    tags: detail.tags.length,
    terms: detail.terms.length,
    audit: audits.length,
  };

  const runGuarded = async (key: string, action: () => Promise<void>) => {
    if (pendingRef.current[key]) return;
    pendingRef.current[key] = true;
    setPendingKeys((prev) => ({ ...prev, [key]: true }));
    try {
      await action();
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      delete pendingRef.current[key];
      setPendingKeys((prev) => ({ ...prev, [key]: false }));
    }
  };

  const handleToggleFav = () => {
    void runGuarded("fav", async () => {
      const res = await toggleFavorite({ entity_type: "table", entity_id: detail.id });
      msg.success(res.favorited ? "已收藏该表" : "已取消收藏");
      await loadDetail();
    });
  };

  const openTableTagModal = () => {
    setTagTarget({ type: "table", id: detail.id, name: detail.name });
    tagForm.setFieldsValue({
      propagate_to_lineage: true,
      propagate_to_columns: false,
    });
    setTagModalOpen(true);
  };

  const openColumnTagModal = (col: ColumnRead) => {
    setTagTarget({ type: "column", id: col.id, name: `${detail.name}.${col.name}` });
    tagForm.setFieldsValue({
      propagate_to_lineage: false,
      propagate_to_columns: false,
    });
    setTagModalOpen(true);
  };

  const openEditTableModal = () => {
    tblForm.setFieldsValue({
      display_name: detail.display_name,
      table_type: detail.table_type,
      owner: detail.owner,
      storage_format: detail.storage_format,
      description: detail.description,
    });
    setEditTableOpen(true);
  };

  const handleDeleteTable = () => {
    Modal.confirm({
      title: `确定删除表「${detail.name}」吗？`,
      content: "将执行软删除并清理其血缘连线，审计记录仍会保留。",
      okText: "删除",
      okType: "danger",
      cancelText: "取消",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await deleteTable(detail.id);
          msg.success("已删除表");
          navigate("/catalog");
        } catch (err) {
          msg.error(getErrorMessage(err));
        }
      },
    });
  };

  const handleTogglePropagation = (tg: EffectiveTagRead, field: "lineage" | "columns") => {
    const attachmentId = tg.attachment_id;
    if (!attachmentId) return;
    const key = `switch-${attachmentId}-${field}`;
    const label = field === "lineage" ? "沿血缘传播" : "向子字段传播";
    void runGuarded(key, async () => {
      const next = field === "lineage" ? !tg.propagate_to_lineage : !tg.propagate_to_columns;
      await updateTagAttachment(
        attachmentId,
        field === "lineage" ? { propagate_to_lineage: next } : { propagate_to_columns: next },
      );
      msg.success(`已${next ? "开启" : "关闭"}「${label}」`);
      await loadDetail();
      if (field === "lineage") reloadLineageIfLoaded();
    });
  };

  const handleDetachTableTag = (tg: EffectiveTagRead) => {
    const attachmentId = tg.attachment_id;
    if (!attachmentId) return;
    void runGuarded(`detach-${attachmentId}`, async () => {
      await detachTag(attachmentId);
      msg.success("已移除标签");
      await loadDetail();
      reloadLineageIfLoaded();
    });
  };

  const handleDetachColumnTag = (tg: EffectiveTagRead) => {
    const attachmentId = tg.attachment_id;
    if (!attachmentId) return;
    void runGuarded(`field-tag-${attachmentId}`, async () => {
      await detachTag(attachmentId);
      msg.success("已移除字段标签");
      await loadDetail();
    });
  };

  const handleUnblock = (tg: EffectiveTagRead) => {
    const blockId = tg.block_id;
    if (!blockId) return;
    void runGuarded(`block-${blockId}`, async () => {
      await unblockPropagation(blockId);
      msg.success("已解除屏蔽，恢复标签传播");
      await loadDetail();
      reloadLineageIfLoaded();
    });
  };

  const handleUnlinkTerm = (tm: GlossaryTermBrief) => {
    const linkId = tm.link_id;
    if (!linkId) return;
    void runGuarded(`unlink-${linkId}`, async () => {
      await unlinkTerm(linkId);
      msg.success("已取消术语关联");
      await loadDetail();
    });
  };

  const handleOpenCreateColumn = () => {
    setEditingCol(null);
    colForm.resetFields();
    colForm.setFieldsValue({
      is_nullable: true,
      is_primary_key: false,
      is_partition_key: false,
    });
    setColModalOpen(true);
  };

  const handleOpenEditColumn = (row: ColumnRead) => {
    setEditingCol(row);
    colForm.setFieldsValue(row);
    setColModalOpen(true);
  };

  const handleDeleteColumn = (row: ColumnRead) => {
    Modal.confirm({
      title: `删除字段「${row.name}」？`,
      okType: "danger",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await deleteColumn(row.id);
          msg.success("字段已删除");
          await loadDetail();
        } catch (err) {
          msg.error(getErrorMessage(err));
          throw err;
        }
      },
    });
  };

  const clearColumnFilters = () => {
    setColQuery("");
    setColFilter("all");
  };

  const handleCopyDdl = async () => {
    const ok = await copyTextToClipboard(detail.ddl_sql || EMPTY_DDL);
    if (ok) msg.success("DDL 已复制到剪贴板");
    else msg.error("复制失败，请手动选择代码文本");
  };

  const openCreateLineage = (mode: "upstream" | "downstream") => {
    setLineageMode(mode);
    lineageForm.resetFields();
    lineageForm.setFieldsValue({ process_type: "sql" });
    setLineageTableOptions([]);
    void searchLineageTables("");
    setLineageModalOpen(true);
  };

  const handleSelectLineageNode = (node: LineageGraphNode) => {
    if (node.node_type === "table") {
      if (node.entity_id !== tableId) navigate(`/tables/${node.entity_id}?tab=lineage`);
      return;
    }
    if (node.node_type !== "process") return;
    const seq = processSeqRef.current + 1;
    processSeqRef.current = seq;
    setProcessDetail(null);
    setProcessDrawerOpen(true);
    setProcessLoading(true);
    void fetchProcess(node.entity_id)
      .then((proc) => {
        if (seq === processSeqRef.current) setProcessDetail(proc);
      })
      .catch((err) => {
        if (seq !== processSeqRef.current) return;
        msg.error(getErrorMessage(err));
        setProcessDrawerOpen(false);
      })
      .finally(() => {
        if (seq === processSeqRef.current) setProcessLoading(false);
      });
  };

  const handleDeleteLineageEdge = (edge: LineageGraphEdge) => {
    const srcNode = graph.nodes.find((n) => n.id === edge.source);
    const dstNode = graph.nodes.find((n) => n.id === edge.target);
    const srcLabel = srcNode?.label || edge.source;
    const dstLabel = dstNode?.label || edge.target;
    Modal.confirm({
      title: "移除该血缘连线？",
      content: `${srcLabel} → ${dstLabel}，移除后对应血缘任务将不再关联此表，可在表详情的血缘模块重新添加。`,
      okType: "danger",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await deleteEdge(edge.edge_id);
          msg.success("已移除血缘连线");
          await loadDetail();
          void loadLineage();
        } catch (err) {
          msg.error(getErrorMessage(err));
        }
      },
    });
  };

  const handleTabKeyDown = (ev: ReactKeyboardEvent<HTMLButtonElement>, current: DetailTab) => {
    if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
    ev.preventDefault();
    const idx = DETAIL_TAB_KEYS.indexOf(current);
    const step = ev.key === "ArrowRight" ? 1 : -1;
    const next = DETAIL_TAB_KEYS[(idx + step + DETAIL_TAB_KEYS.length) % DETAIL_TAB_KEYS.length];
    setActiveTab(next);
    const nextBtn = tabRefs.current[next];
    if (nextBtn) nextBtn.focus();
  };

  const renderFieldAnnotations = (col: ColumnRead) => (
    <div className="td-cell-tags">
      {col.tags.map((tg) => {
        const closable = canEdit && tg.source === "direct" && !!tg.attachment_id;
        return (
          <TagBadge
            key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
            name={tg.classification_name}
            color={tg.color}
            source={tg.source}
            blocked={tg.blocked}
            blockReason={tg.block_reason}
            path={tg.propagation_path}
            closable={closable}
            onClose={closable ? () => handleDetachColumnTag(tg) : undefined}
          />
        );
      })}
      {col.terms.map((tm) => (
        <button
          key={tm.id}
          type="button"
          className="td-term-chip"
          title={`查看业务术语：${tm.name}`}
          onClick={() => navigate(`/glossary?term_id=${tm.id}`)}
        >
          <BookOutlined />
          <span>{tm.abbreviation || tm.name}</span>
        </button>
      ))}
      {canEdit ? (
        <button
          type="button"
          className="td-add-tag"
          aria-label={`为字段 ${col.name} 挂载标签`}
          title="挂载标签"
          onClick={() => openColumnTagModal(col)}
        >
          <PlusOutlined />
        </button>
      ) : null}
      {!canEdit && col.tags.length === 0 && col.terms.length === 0 ? (
        <span className="td-empty-cell">{EMPTY_TEXT}</span>
      ) : null}
    </div>
  );

  return (
    <div className="td-page">
      <nav className="td-crumb" aria-label="面包屑">
        <button type="button" className="td-crumb-back" onClick={() => navigate("/catalog")}>
          <ArrowLeftOutlined />
          资产目录
        </button>
        <span className="td-crumb-path">
          <span className="td-crumb-sep">/</span>
          <span>{detail.data_source_name}</span>
          <span className="td-crumb-sep">/</span>
          <span className="td-crumb-now">{detail.database_name}</span>
        </span>
      </nav>

      <header className="td-hero">
        <div className="td-hero-top">
          <div className="td-title-left">
            <div className="td-title-row">
              <h1 className="td-name">{detail.name}</h1>
              {detail.display_name ? <span className="td-cn">{detail.display_name}</span> : null}
              <span className="td-meta-pill is-blue">
                {TABLE_TYPE_LABELS[detail.table_type] || detail.table_type}
              </span>
              {detail.storage_format ? (
                <span className="td-meta-pill is-slate">{detail.storage_format}</span>
              ) : null}
              {!canEdit ? (
                <span className="td-meta-pill is-slate td-readonly">
                  <LockOutlined />
                  只读
                </span>
              ) : null}
            </div>
            {detail.description ? (
              <p className="td-desc">{detail.description}</p>
            ) : (
              <p className="td-desc td-desc-empty">暂无表描述</p>
            )}
          </div>

          <div className="td-actions">
            <button
              type="button"
              className={`td-btn${detail.is_favorited ? " is-fav" : ""}`}
              aria-pressed={detail.is_favorited}
              disabled={!!pendingKeys.fav}
              onClick={handleToggleFav}
            >
              {detail.is_favorited ? <StarFilled /> : <StarOutlined />}
              <span>{detail.is_favorited ? "已收藏" : "收藏"}</span>
            </button>
            {canEdit ? (
              <>
                <button type="button" className="td-btn" onClick={openTableTagModal}>
                  <TagsOutlined />
                  <span>打标签</span>
                </button>
                <button
                  type="button"
                  className="td-btn td-btn-primary"
                  onClick={openEditTableModal}
                >
                  <EditOutlined />
                  <span>编辑表信息</span>
                </button>
                <div className="td-more" ref={moreRef}>
                  <button
                    type="button"
                    className="td-icon-btn"
                    aria-label="更多操作"
                    aria-haspopup="menu"
                    aria-expanded={moreOpen}
                    onClick={() => setMoreOpen((v) => !v)}
                  >
                    <EllipsisOutlined />
                  </button>
                  {moreOpen ? (
                    <div className="td-menu" role="menu">
                      <button
                        type="button"
                        role="menuitem"
                        className="td-menu-danger"
                        onClick={() => {
                          setMoreOpen(false);
                          handleDeleteTable();
                        }}
                      >
                        <DeleteOutlined />
                        <span>删除此表…</span>
                      </button>
                    </div>
                  ) : null}
                </div>
              </>
            ) : null}
          </div>
        </div>

        <dl className="td-facts">
          <div className="td-fact">
            <dt>负责人</dt>
            <dd>{detail.owner || EMPTY_TEXT}</dd>
          </div>
          <div className="td-fact">
            <dt>字段</dt>
            <dd>
              <button type="button" className="td-fact-link" onClick={() => goToTab("schema")}>
                {totalColumns} 个字段 · 主键 {pkCount}
              </button>
            </dd>
          </div>
          <div className="td-fact">
            <dt>血缘影响</dt>
            <dd>
              <button type="button" className="td-fact-link" onClick={() => goToTab("lineage")}>
                上游 {detail.upstream_count} · 下游 {detail.downstream_count}
              </button>
            </dd>
          </div>
          <div className="td-fact">
            <dt>业务术语</dt>
            <dd>
              <button type="button" className="td-fact-link" onClick={() => goToTab("terms")}>
                已关联 {detail.terms.length} 项
              </button>
            </dd>
          </div>
          <div className="td-fact">
            <dt>最近更新</dt>
            <dd>
              {formatDateTime(detail.updated_at)}
              <span className="td-fact-sub"> · v{detail.version}</span>
            </dd>
          </div>
        </dl>

        <div className="td-gov">
          <div className="td-gov-main">
            <span className="td-gov-label">分类标签</span>
            {summaryTags.length > 0 ? (
              <>
                {govVisibleTags.map((tg) => (
                  <TagBadge
                    key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                    name={tg.classification_name}
                    color={tg.color}
                    source={tg.source}
                    blocked={tg.blocked}
                    blockReason={tg.block_reason}
                    path={tg.propagation_path}
                    onClick={() => goToTab("tags")}
                  />
                ))}
                {govMoreCount > 0 ? <span className="td-gov-more">+{govMoreCount}</span> : null}
                <span className="td-gov-counts">
                  直接 {directCount} · 继承 {inheritedCount} · 已屏蔽 {blockedCount}
                </span>
              </>
            ) : (
              <>
                <span className="td-gov-empty">暂无分类标签</span>
                {canEdit ? (
                  <button type="button" className="td-link-btn" onClick={() => goToTab("tags")}>
                    去打标签 →
                  </button>
                ) : null}
              </>
            )}
          </div>
          <button type="button" className="td-link-btn td-gov-link" onClick={() => goToTab("tags")}>
            查看标签与传播 →
          </button>
        </div>
      </header>

      <div className="td-card" ref={cardRef}>
        <div className="td-modnav" role="tablist" aria-label="资产信息模块" ref={navRef}>
          {DETAIL_TABS.map((tab) => {
            const active = activeTab === tab.key;
            const count = tabCounts[tab.key];
            return (
              <button
                key={tab.key}
                ref={(el) => {
                  tabRefs.current[tab.key] = el;
                }}
                type="button"
                role="tab"
                id={`tab-${tab.key}`}
                aria-controls={`panel-${tab.key}`}
                aria-selected={active}
                tabIndex={active ? 0 : -1}
                className={`td-modtab${active ? " is-active" : ""}`}
                onClick={() => setActiveTab(tab.key)}
                onKeyDown={(ev) => handleTabKeyDown(ev, tab.key)}
              >
                {tab.label}
                {count !== undefined ? <span className="td-count">{count}</span> : null}
              </button>
            );
          })}
        </div>

        <section
          className="td-panel"
          id={`panel-${activeTab}`}
          role="tabpanel"
          aria-labelledby={`tab-${activeTab}`}
        >
          {activeTab === "schema" ? (
            <>
              <div className="td-toolbar">
                <div className="td-toolbar-left">
                  <label className="td-search">
                    <SearchOutlined className="td-search-icon" />
                    <input
                      type="search"
                      value={colQuery}
                      onChange={(ev) => setColQuery(ev.target.value)}
                      placeholder="搜索字段名、中文名或类型"
                      aria-label="搜索字段名、中文名或类型"
                    />
                  </label>
                  <div className="td-chips" role="group" aria-label="字段快速筛选">
                    <button
                      type="button"
                      className={`td-chip${colFilter === "all" ? " is-active" : ""}`}
                      aria-pressed={colFilter === "all"}
                      onClick={() => setColFilter("all")}
                    >
                      全部 {totalColumns}
                    </button>
                    <button
                      type="button"
                      className={`td-chip${colFilter === "pk" ? " is-active" : ""}`}
                      aria-pressed={colFilter === "pk"}
                      onClick={() => setColFilter("pk")}
                    >
                      主键 {pkCount}
                    </button>
                    <button
                      type="button"
                      className={`td-chip${colFilter === "annotated" ? " is-active" : ""}`}
                      aria-pressed={colFilter === "annotated"}
                      onClick={() => setColFilter("annotated")}
                    >
                      已标注 {annotatedCount}
                    </button>
                  </div>
                </div>
                {canEdit ? (
                  <button
                    type="button"
                    className="td-btn td-btn-primary"
                    onClick={handleOpenCreateColumn}
                  >
                    <PlusOutlined />
                    <span>新增字段</span>
                  </button>
                ) : null}
              </div>

              {isFiltering ? (
                <p className="td-result-note">
                  匹配 <strong>{filteredColumns.length}</strong> / {totalColumns} 个字段
                </p>
              ) : null}

              {filteredColumns.length === 0 ? (
                <div className="td-empty-inline">
                  没有匹配的字段。
                  <button type="button" className="td-link-btn" onClick={clearColumnFilters}>
                    清除筛选条件
                  </button>
                </div>
              ) : isCompact ? (
                <div className="td-field-cards">
                  {filteredColumns.map((col) => (
                    <article
                      className={`td-fcard${col.id === flashColumnId ? " td-row-flash" : ""}`}
                      id={`td-field-${col.id}`}
                      key={col.id}
                    >
                      <div className="td-fcard-head">
                        <span className="td-fcard-ord">#{col.ordinal_position}</span>
                        <span className="td-fname mono-text">{col.name}</span>
                        {col.is_primary_key ? (
                          <span className="td-mini-tag td-mini-pk">PK</span>
                        ) : null}
                        {col.is_partition_key ? (
                          <span className="td-mini-tag td-mini-part">分区</span>
                        ) : null}
                        {canEdit ? (
                          <span className="td-fcard-actions">
                            <button
                              type="button"
                              className="td-icon-btn"
                              aria-label={`编辑字段 ${col.name}`}
                              title="编辑字段"
                              onClick={() => handleOpenEditColumn(col)}
                            >
                              <EditOutlined />
                            </button>
                            <button
                              type="button"
                              className="td-icon-btn td-icon-danger"
                              aria-label={`删除字段 ${col.name}`}
                              title="删除字段"
                              onClick={() => handleDeleteColumn(col)}
                            >
                              <DeleteOutlined />
                            </button>
                          </span>
                        ) : null}
                      </div>
                      <div className="td-fcard-meta">
                        <span className="mono-text">{col.data_type}</span>
                        <span className="td-dot">·</span>
                        <span>{col.is_nullable ? "可空" : "非空"}</span>
                      </div>
                      {col.comment ? <div className="td-fcomment">{col.comment}</div> : null}
                      {col.description ? (
                        <ExpandableText text={col.description} className="td-fdesc" />
                      ) : null}
                      {col.remark ? (
                        <ExpandableText text={col.remark} prefix="备注：" className="td-fremark" />
                      ) : null}
                      {!col.comment && !col.description && !col.remark ? (
                        <div className="td-fcomment td-empty-cell">{EMPTY_TEXT}</div>
                      ) : null}
                      {renderFieldAnnotations(col)}
                    </article>
                  ))}
                </div>
              ) : (
                <div className="td-fields-table-wrap">
                  <table className="td-ftable" aria-label="字段列表">
                    <colgroup>
                      <col className="td-fcol-ord" />
                      <col className="td-fcol-name" />
                      <col className="td-fcol-null" />
                      <col />
                      <col className="td-fcol-tags" />
                      {canEdit ? <col className="td-fcol-actions" /> : null}
                    </colgroup>
                    <thead>
                      <tr>
                        <th scope="col">#</th>
                        <th scope="col">字段名 / 类型</th>
                        <th scope="col">可空</th>
                        <th scope="col">中文名与说明</th>
                        <th scope="col">标签与术语</th>
                        {canEdit ? (
                          <th scope="col" className="td-th-actions">
                            操作
                          </th>
                        ) : null}
                      </tr>
                    </thead>
                    <tbody>
                      {filteredColumns.map((col) => (
                        <tr
                          key={col.id}
                          id={`td-field-${col.id}`}
                          className={col.id === flashColumnId ? "td-row-flash" : undefined}
                        >
                          <td className="td-fcell-ord">{col.ordinal_position}</td>
                          <td>
                            <div className="td-fname-line">
                              <span className="td-fname mono-text">{col.name}</span>
                              {col.is_primary_key ? (
                                <span className="td-mini-tag td-mini-pk">PK</span>
                              ) : null}
                              {col.is_partition_key ? (
                                <span className="td-mini-tag td-mini-part">分区</span>
                              ) : null}
                            </div>
                            <div className="td-ftype mono-text">{col.data_type}</div>
                          </td>
                          <td>
                            {col.is_nullable ? (
                              <span className="td-null-yes">可空</span>
                            ) : (
                              <span className="td-null-no">非空</span>
                            )}
                          </td>
                          <td>
                            <div className="td-fcell-desc">
                              {col.comment ? (
                                <div className="td-fcomment">{col.comment}</div>
                              ) : null}
                              {col.description ? (
                                <ExpandableText text={col.description} className="td-fdesc" />
                              ) : null}
                              {col.remark ? (
                                <ExpandableText
                                  text={col.remark}
                                  prefix="备注："
                                  className="td-fremark"
                                />
                              ) : null}
                              {!col.comment && !col.description && !col.remark ? (
                                <span className="td-empty-cell">{EMPTY_TEXT}</span>
                              ) : null}
                            </div>
                          </td>
                          <td>{renderFieldAnnotations(col)}</td>
                          {canEdit ? (
                            <td>
                              <div className="td-row-actions">
                                <button
                                  type="button"
                                  className="td-icon-btn"
                                  aria-label={`编辑字段 ${col.name}`}
                                  title="编辑字段"
                                  onClick={() => handleOpenEditColumn(col)}
                                >
                                  <EditOutlined />
                                </button>
                                <button
                                  type="button"
                                  className="td-icon-btn td-icon-danger"
                                  aria-label={`删除字段 ${col.name}`}
                                  title="删除字段"
                                  onClick={() => handleDeleteColumn(col)}
                                >
                                  <DeleteOutlined />
                                </button>
                              </div>
                            </td>
                          ) : null}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}

          {activeTab === "lineage" ? (
            <>
              <div className="td-toolbar">
                <div className="td-toolbar-left">
                  <Select<"both" | "upstream" | "downstream">
                    className="td-lineage-select"
                    value={lineageDirection}
                    options={LINEAGE_DIRECTION_OPTIONS}
                    onChange={(v) => setLineageDirection(v)}
                    aria-label="血缘查看方向"
                  />
                  <Select<number>
                    className="td-lineage-select"
                    value={lineageDepth}
                    options={[1, 2, 3, 4, 5].map((d) => ({ value: d, label: `${d} 层深度` }))}
                    onChange={(v) => setLineageDepth(v)}
                    aria-label="血缘查看深度"
                  />
                  <span className="td-summary-inline">
                    <span>
                      节点<b>{graph.nodes.length}</b>
                    </span>
                    <span>
                      连线<b>{graph.edges.length}</b>
                    </span>
                  </span>
                </div>
                <div className="td-lineage-actions">
                  {canEdit ? (
                    <>
                      <button
                        type="button"
                        className="td-btn td-btn-sm"
                        onClick={() => openCreateLineage("upstream")}
                      >
                        <PlusOutlined />
                        <span>新增上游血缘</span>
                      </button>
                      <button
                        type="button"
                        className="td-btn td-btn-primary td-btn-sm"
                        onClick={() => openCreateLineage("downstream")}
                      >
                        <PlusOutlined />
                        <span>新增下游血缘</span>
                      </button>
                    </>
                  ) : null}
                </div>
              </div>
              <p className="td-hint td-hint-block">
                以当前表为中心展示{lineageDepth} 层
                {lineageDirection === "both"
                  ? "上下游"
                  : lineageDirection === "upstream"
                    ? "上游"
                    : "下游"}
                关系；点击表节点可跳转对应表详情，点击任务节点可查看任务详情
                <span className="td-hint-mobile">，可左右滑动查看</span>。
              </p>
              <div className="td-graph-wrap" ref={graphWrapRef}>
                <LineageGraph
                  key={isMobile ? "mobile" : isCompact ? "compact" : "desktop"}
                  graph={graph}
                  height={isMobile ? 340 : 440}
                  canEdit={canEdit}
                  onDeleteEdge={handleDeleteLineageEdge}
                  onSelectNode={handleSelectLineageNode}
                  emptyDescription={
                    canEdit
                      ? "可点击上方「新增上游血缘」或「新增下游血缘」建立依赖链路"
                      : "当前表尚未建立上下游依赖关系"
                  }
                />
              </div>
            </>
          ) : null}

          {activeTab === "tags" ? (
            detail.tags.length === 0 ? (
              <div className="td-empty">
                <div className="td-empty-icon">
                  <TagsOutlined />
                </div>
                <h3 className="td-empty-title">尚未挂载分类标签</h3>
                <p className="td-empty-desc">
                  挂载后可控制向血缘与向子字段传播；继承标签可单点屏蔽
                </p>
                {canEdit ? (
                  <button
                    type="button"
                    className="td-btn td-btn-primary"
                    onClick={openTableTagModal}
                  >
                    <PlusOutlined />
                    <span>挂载标签</span>
                  </button>
                ) : null}
              </div>
            ) : (
              <>
                <div className="td-toolbar">
                  <div className="td-summary-inline">
                    <span>
                      直接挂载<b>{directCount}</b>
                    </span>
                    <span>
                      继承标签<b>{inheritedCount}</b>
                    </span>
                    <span>
                      已屏蔽<b>{blockedCount}</b>
                    </span>
                  </div>
                  {canEdit ? (
                    <button
                      type="button"
                      className="td-btn td-btn-primary"
                      onClick={openTableTagModal}
                    >
                      <PlusOutlined />
                      <span>挂载标签</span>
                    </button>
                  ) : null}
                </div>
                <p className="td-hint td-hint-block">
                  直接挂载的标签可分别控制「沿血缘传播」与「向子字段传播」；继承标签可单点屏蔽，屏蔽后标签不再生效并阻断继续扩散。
                </p>

                <div className="td-group">
                  <div className="td-group-head">
                    <h3>直接挂载</h3>
                    <span className="td-count">{directCount}</span>
                    <span className="td-group-note">挂载在当前表上的标签</span>
                  </div>
                  {directTags.length === 0 ? (
                    <div className="td-group-empty">
                      <span>尚未直接挂载标签</span>
                      {canEdit ? (
                        <button
                          type="button"
                          className="td-btn td-btn-sm"
                          onClick={openTableTagModal}
                        >
                          <PlusOutlined />
                          <span>挂载标签</span>
                        </button>
                      ) : null}
                    </div>
                  ) : (
                    directTags.map((tg) => {
                      const attachmentId = tg.attachment_id;
                      const attrEntries = Object.entries(tg.attributes_json || {});
                      return (
                        <div
                          className="td-tagrow"
                          key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                        >
                          <div className="td-tagrow-info">
                            <div className="td-tagrow-title">
                              <TagBadge
                                name={tg.classification_name}
                                color={tg.color}
                                source={tg.source}
                                blocked={tg.blocked}
                                blockReason={tg.block_reason}
                                path={tg.propagation_path}
                              />
                            </div>
                            {attrEntries.length > 0 ? (
                              <div className="td-tagrow-sub">
                                <b>属性：</b>
                                {attrEntries.map(([attrKey, attrValue], idx) => (
                                  <span key={attrKey}>
                                    {idx > 0 ? " · " : ""}
                                    <span className="mono-text">
                                      {attrKey} = {formatAttrValue(attrValue)}
                                    </span>
                                  </span>
                                ))}
                              </div>
                            ) : null}
                          </div>
                          {canEdit && attachmentId ? (
                            <div className="td-tagrow-actions">
                              <span className="td-switch">
                                <span>沿血缘传播</span>
                                <button
                                  type="button"
                                  role="switch"
                                  aria-checked={tg.propagate_to_lineage}
                                  aria-label={`沿血缘传播 ${tg.classification_name}`}
                                  className="td-switch-btn"
                                  disabled={!!pendingKeys[`switch-${attachmentId}-lineage`]}
                                  onClick={() => handleTogglePropagation(tg, "lineage")}
                                >
                                  <span className="td-switch-knob" />
                                </button>
                              </span>
                              <span className="td-switch">
                                <span>向子字段传播</span>
                                <button
                                  type="button"
                                  role="switch"
                                  aria-checked={tg.propagate_to_columns}
                                  aria-label={`向子字段传播 ${tg.classification_name}`}
                                  className="td-switch-btn"
                                  disabled={!!pendingKeys[`switch-${attachmentId}-columns`]}
                                  onClick={() => handleTogglePropagation(tg, "columns")}
                                >
                                  <span className="td-switch-knob" />
                                </button>
                              </span>
                              <button
                                type="button"
                                className="td-text-btn td-text-danger"
                                disabled={!!pendingKeys[`detach-${attachmentId}`]}
                                onClick={() => handleDetachTableTag(tg)}
                              >
                                移除
                              </button>
                            </div>
                          ) : null}
                        </div>
                      );
                    })
                  )}
                </div>

                <div className="td-group">
                  <div className="td-group-head">
                    <h3>继承标签</h3>
                    <span className="td-count">{inheritedCount}</span>
                    <span className="td-group-note">来自上游血缘或父字段传播</span>
                  </div>
                  {inheritedTags.length === 0 ? (
                    <div className="td-group-empty-note">
                      暂无继承标签；上游标签开启传播后会出现在这里
                    </div>
                  ) : (
                    inheritedTags.map((tg) => {
                      const canActOnBlock = tg.blocked ? !!tg.block_id : true;
                      return (
                        <div
                          className="td-tagrow"
                          key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                        >
                          <div className="td-tagrow-info">
                            <div className="td-tagrow-title">
                              <TagBadge
                                name={tg.classification_name}
                                color={tg.color}
                                source={tg.source}
                                blocked={tg.blocked}
                                blockReason={tg.block_reason}
                                path={tg.propagation_path}
                              />
                              {tg.blocked ? (
                                <span className="td-state td-state-off">
                                  <StopOutlined />
                                  已屏蔽
                                </span>
                              ) : (
                                <span className="td-state td-state-ok">
                                  <CheckCircleOutlined />
                                  传播生效
                                </span>
                              )}
                            </div>
                            <TagPropagationPath path={tg.propagation_path || []} />
                            {tg.blocked && tg.block_reason ? (
                              <div className="td-block-reason">
                                <span className="td-inline-label">屏蔽原因</span>
                                {tg.block_reason}
                              </div>
                            ) : null}
                          </div>
                          {canEdit && canActOnBlock ? (
                            <div className="td-tagrow-actions">
                              {tg.blocked ? (
                                <button
                                  type="button"
                                  className="td-btn td-btn-sm"
                                  disabled={!!pendingKeys[`block-${tg.block_id}`]}
                                  onClick={() => handleUnblock(tg)}
                                >
                                  <UndoOutlined />
                                  <span>解除屏蔽</span>
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  className="td-btn td-btn-sm"
                                  onClick={() => {
                                    blockForm.resetFields();
                                    setBlockTarget(tg);
                                  }}
                                >
                                  <StopOutlined />
                                  <span>屏蔽传播</span>
                                </button>
                              )}
                            </div>
                          ) : null}
                        </div>
                      );
                    })
                  )}
                </div>
              </>
            )
          ) : null}

          {activeTab === "terms" ? (
            detail.terms.length === 0 ? (
              <div className="td-empty">
                <div className="td-empty-icon">
                  <BookOutlined />
                </div>
                <h3 className="td-empty-title">暂无关联术语</h3>
                <p className="td-empty-desc">关联业务术语后，可统一指标口径与业务定义</p>
                {canEdit ? (
                  <button
                    type="button"
                    className="td-btn td-btn-primary"
                    onClick={() => setTermModalOpen(true)}
                  >
                    <PlusOutlined />
                    <span>关联术语</span>
                  </button>
                ) : null}
              </div>
            ) : (
              <>
                <div className="td-toolbar">
                  <p className="td-hint">
                    已关联 {detail.terms.length} 个业务术语；术语用于统一业务口径与指标定义。
                  </p>
                  {canEdit ? (
                    <button
                      type="button"
                      className="td-btn td-btn-primary"
                      onClick={() => setTermModalOpen(true)}
                    >
                      <PlusOutlined />
                      <span>关联术语</span>
                    </button>
                  ) : null}
                </div>
                <div className="td-term-list">
                  {detail.terms.map((tm) => (
                    <article className="td-termrow" key={tm.id}>
                      <div className="td-termrow-icon">
                        <BookOutlined />
                      </div>
                      <div className="td-termrow-main">
                        <div className="td-termrow-title">
                          <span className="td-term-name">{tm.name}</span>
                          {tm.abbreviation ? (
                            <span className="td-abbr">{tm.abbreviation}</span>
                          ) : null}
                        </div>
                        <div className="td-termrow-sub">
                          所属分类：{tm.category_name || EMPTY_TEXT}
                        </div>
                      </div>
                      <div className="td-termrow-actions">
                        <button
                          type="button"
                          className="td-link-btn"
                          onClick={() => navigate(`/glossary?term_id=${tm.id}`)}
                        >
                          查看术语 →
                        </button>
                        {canEdit && tm.link_id ? (
                          <button
                            type="button"
                            className="td-text-btn td-text-danger"
                            disabled={!!pendingKeys[`unlink-${tm.link_id}`]}
                            onClick={() => handleUnlinkTerm(tm)}
                          >
                            解除关联
                          </button>
                        ) : null}
                      </div>
                    </article>
                  ))}
                </div>
              </>
            )
          ) : null}

          {activeTab === "props" ? (
            <>
              <div className="td-section">
                <div className="td-section-head">
                  <div className="td-section-title">
                    <h3>自定义扩展属性</h3>
                    <span className="td-count">{customAttrs.length}</span>
                  </div>
                </div>
                {customAttrs.length === 0 ? (
                  <p className="td-empty-line">暂无扩展属性</p>
                ) : (
                  <div className="td-kv-grid">
                    {customAttrs.map(([attrKey, attrValue]) => (
                      <div className="td-kv" key={attrKey}>
                        <div className="td-kv-label">{attrKey}</div>
                        <div className="td-kv-value">{formatAttrValue(attrValue)}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div className="td-section">
                <div className="td-section-head">
                  <div className="td-section-title">
                    <h3>DDL SQL</h3>
                  </div>
                  <button type="button" className="td-btn td-btn-sm" onClick={handleCopyDdl}>
                    <CopyOutlined />
                    <span>复制 DDL</span>
                  </button>
                </div>
                <pre className="td-code">{detail.ddl_sql || EMPTY_DDL}</pre>
              </div>
            </>
          ) : null}

          {activeTab === "audit" ? (
            <>
              <div className="td-toolbar">
                <p className="td-hint">
                  按时间倒序展示当前表最近 30
                  条变更记录；编辑、打标、屏蔽传播与术语关联都会自动留痕。
                  {audits.length >= 30 ? " 仅显示最近 30 条。" : ""}
                </p>
              </div>
              {audits.length === 0 ? (
                <div className="td-empty">
                  <div className="td-empty-icon">
                    <HistoryOutlined />
                  </div>
                  <h3 className="td-empty-title">暂无变更审计记录</h3>
                  <p className="td-empty-desc">该表的编辑、打标与术语关联操作会自动记录在这里</p>
                </div>
              ) : (
                <div className="td-audit-list">
                  {audits.map((a) => (
                    <article className="td-audit" key={a.id}>
                      <div className="td-audit-head">
                        <div className="td-audit-title">
                          <span className={`td-audit-pill td-audit-tone-${actionTone(a.action)}`}>
                            {AUDIT_ACTION_LABELS[a.action] || a.action}
                          </span>
                          <span className="td-audit-summary">
                            {a.summary || a.entity_label || EMPTY_TEXT}
                          </span>
                        </div>
                        <div className="td-audit-meta">
                          <span>@{a.actor_name}</span>
                          <span className="td-dot">·</span>
                          <span className="mono-text">{formatDateTime(a.created_at)}</span>
                        </div>
                      </div>
                      {a.changes && a.changes.length > 0 ? (
                        <div className="td-diff">
                          <div className="td-diff-head">
                            <span>变更字段</span>
                            <span>变更前</span>
                            <span>变更后</span>
                          </div>
                          <AuditChangeList changes={a.changes} />
                        </div>
                      ) : null}
                    </article>
                  ))}
                </div>
              )}
            </>
          ) : null}
        </section>
      </div>

      {/* 编辑表信息 */}
      <EntityModal
        open={editTableOpen}
        title="编辑表元数据"
        icon={<EditOutlined />}
        tone="brand"
        form={tblForm}
        okText="保存修改"
        onCancel={() => setEditTableOpen(false)}
        onFinish={async (vals) => {
          try {
            await updateTable(detail.id, { ...vals, version: detail.version });
            msg.success("保存成功");
            setEditTableOpen(false);
            void loadDetail();
            reloadLineageIfLoaded();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item name="display_name" label="中文展示名">
          <Input maxLength={128} placeholder="例如：交易订单明细宽表" allowClear />
        </Form.Item>
        <Form.Item name="owner" label="负责人">
          <Input maxLength={64} allowClear />
        </Form.Item>
        <Form.Item name="storage_format" label="存储格式 / 引擎" className="form-span-full">
          <Input maxLength={64} allowClear />
        </Form.Item>
        <Form.Item name="description" label="表描述" className="form-span-full">
          <Input.TextArea rows={3} maxLength={512} showCount />
        </Form.Item>
      </EntityModal>

      {/* 新增/编辑字段 */}
      <EntityModal
        open={colModalOpen}
        title={editingCol ? "编辑字段" : "新增字段"}
        icon={editingCol ? <EditOutlined /> : <PlusOutlined />}
        tone={editingCol ? "brand" : "purple"}
        form={colForm}
        okText={editingCol ? "保存修改" : "新增字段"}
        onCancel={() => setColModalOpen(false)}
        onFinish={async (vals) => {
          try {
            if (editingCol) {
              await updateColumn(editingCol.id, vals);
              msg.success("字段已更新");
            } else {
              await createColumn(detail.id, vals);
              msg.success("字段已新增");
            }
            setColModalOpen(false);
            void loadDetail();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="name"
          label="字段名"
          rules={[
            { required: true, whitespace: true, message: "请输入字段名" },
            { max: 128, message: "最多 128 个字符" },
          ]}
        >
          <Input placeholder="例如 user_id" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="data_type"
          label="字段类型"
          rules={[
            { required: true, whitespace: true, message: "请输入字段类型" },
            { max: 128, message: "最多 128 个字符" },
          ]}
        >
          <Input placeholder="例如 varchar(64) / bigint" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="comment"
          label="中文名"
          className="form-span-full"
          rules={[{ max: 512, message: "最多 512 个字符" }]}
        >
          <Input placeholder="例如：下单用户ID" maxLength={512} allowClear />
        </Form.Item>
        <div className="field-switch-grid form-span-full">
          <Form.Item name="is_primary_key" valuePropName="checked" noStyle>
            <SwitchField label="主键" />
          </Form.Item>
          <Form.Item name="is_nullable" valuePropName="checked" noStyle>
            <SwitchField label="允许为空" />
          </Form.Item>
          <Form.Item name="is_partition_key" valuePropName="checked" noStyle>
            <SwitchField label="分区键" />
          </Form.Item>
        </div>
        <Form.Item name="description" label="字段说明">
          <Input.TextArea
            showCount
            autoSize={{ minRows: 3, maxRows: 8 }}
            placeholder="说明字段业务含义、取值口径与计算逻辑"
          />
        </Form.Item>
        <Form.Item name="remark" label="备注">
          <Input.TextArea
            showCount
            autoSize={{ minRows: 3, maxRows: 8 }}
            placeholder="补充注意事项、特殊场景或维护说明"
          />
        </Form.Item>
      </EntityModal>

      {/* 挂载标签 */}
      <EntityModal
        open={tagModalOpen}
        title={`挂载标签 → ${tagTarget.name}`}
        icon={<TagsOutlined />}
        tone="purple"
        form={tagForm}
        okText="挂载标签"
        onCancel={() => setTagModalOpen(false)}
        onFinish={async (vals) => {
          try {
            await attachTag({
              entity_type: tagTarget.type,
              entity_id: tagTarget.id,
              classification_id: vals.classification_id,
              propagate_to_lineage: !!vals.propagate_to_lineage,
              propagate_to_columns: !!vals.propagate_to_columns,
            });
            msg.success("标签挂载成功");
            setTagModalOpen(false);
            tagForm.resetFields();
            void loadDetail();
            reloadLineageIfLoaded();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="classification_id"
          label="选择标签"
          className="form-span-full"
          rules={[{ required: true, message: "请选择标签" }]}
        >
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="输入关键字搜索标签"
            options={allTags.map((c) => ({ value: c.id, label: c.name }))}
          />
        </Form.Item>
        {tagTarget.type === "table" ? (
          <div className="field-switch-grid form-span-full">
            <Form.Item name="propagate_to_lineage" valuePropName="checked" noStyle>
              <SwitchField label="沿血缘传播" />
            </Form.Item>
            <Form.Item name="propagate_to_columns" valuePropName="checked" noStyle>
              <SwitchField label="向字段传播" />
            </Form.Item>
          </div>
        ) : null}
      </EntityModal>

      {/* 屏蔽传播 */}
      <EntityModal
        open={!!blockTarget}
        title={`屏蔽传播标签：${blockTarget?.classification_name || ""}`}
        icon={<StopOutlined />}
        tone="warning"
        destructive
        form={blockForm}
        okText="确认屏蔽"
        onCancel={() => setBlockTarget(null)}
        onFinish={async (vals) => {
          if (!blockTarget) return;
          try {
            await blockPropagation({
              entity_type: "table",
              entity_id: detail.id,
              classification_id: blockTarget.classification_id,
              source_entity_type: blockTarget.source_entity_type as "table" | "column",
              source_entity_id: blockTarget.source_entity_id,
              reason: vals.reason,
            });
            msg.success("已屏蔽传播并阻断继续扩散");
            setBlockTarget(null);
            void loadDetail();
            reloadLineageIfLoaded();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item name="reason" label="屏蔽原因" className="form-span-full">
          <Input.TextArea
            rows={3}
            maxLength={255}
            showCount
            placeholder="例如：已脱敏聚合，不再包含敏感明文"
          />
        </Form.Item>
      </EntityModal>

      {/* 关联术语 */}
      <EntityModal
        open={termModalOpen}
        title="关联业务术语"
        icon={<LinkOutlined />}
        tone="success"
        form={termForm}
        okText="确认关联"
        onCancel={() => setTermModalOpen(false)}
        onFinish={async (vals) => {
          try {
            await linkTerm({
              term_id: vals.term_id,
              entity_type: "table",
              entity_id: detail.id,
            });
            msg.success("术语关联成功");
            setTermModalOpen(false);
            termForm.resetFields();
            void loadDetail();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="term_id"
          label="选择术语"
          className="form-span-full"
          rules={[{ required: true, message: "请选择术语" }]}
        >
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="输入关键字搜索术语"
            options={allTerms.map((t) => ({
              value: t.id,
              label: `${t.category_name} / ${t.name}`,
            }))}
          />
        </Form.Item>
      </EntityModal>

      {/* 新增血缘任务（上游 / 下游） */}
      <EntityModal
        open={lineageModalOpen}
        title={lineageMode === "upstream" ? "新增上游血缘" : "新增下游血缘"}
        icon={<PlusOutlined />}
        tone="purple"
        form={lineageForm}
        okText="创建血缘任务"
        width={640}
        onCancel={() => setLineageModalOpen(false)}
        onFinish={async (vals) => {
          if (!detail) return;
          const pickIds = (raw: unknown): number[] =>
            Array.isArray(raw)
              ? raw
                  .map((item) => {
                    if (typeof item === "number") return item;
                    const value = (item as { value?: unknown } | null)?.value;
                    return typeof value === "number" ? value : Number(value);
                  })
                  .filter((n) => Number.isFinite(n) && n > 0)
              : [];
          // 当前表固定为链路的一端：新增上游时它作目标表，新增下游时它作源表
          const picked = pickIds(
            lineageMode === "upstream" ? vals.input_table_ids : vals.output_table_ids,
          );
          if (picked.length === 0) {
            msg.warning("请至少选择一张对端表");
            return;
          }
          const inputIds = lineageMode === "upstream" ? picked : [detail.id];
          const outputIds = lineageMode === "upstream" ? [detail.id] : picked;
          try {
            await createProcess({
              name: String(vals.name).trim(),
              process_type: vals.process_type,
              owner: vals.owner?.trim() || undefined,
              description: vals.description || undefined,
              sql_text: vals.sql_text || undefined,
              input_table_ids: inputIds,
              output_table_ids: outputIds,
            });
            msg.success(lineageMode === "upstream" ? "上游血缘已创建" : "下游血缘已创建");
            setLineageModalOpen(false);
            await loadDetail();
            void loadLineage();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <div className="td-lineage-fixed form-span-full">
          <span className="ui-section-label">当前表</span>
          <span className="td-lineage-fixed-name">
            {detail ? `${detail.database_name}.${detail.name}` : ""}
          </span>
          <span className="td-lineage-fixed-role">
            {lineageMode === "upstream" ? "固定为下游目标表（Output）" : "固定为上游源表（Input）"}
          </span>
        </div>
        <Form.Item
          name="name"
          label="任务名称"
          rules={[{ required: true, whitespace: true, message: "请输入任务名称" }]}
        >
          <Input placeholder="例如 spark_dwd_order_detail" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="process_type"
          label="任务类型"
          rules={[{ required: true, message: "请选择任务类型" }]}
        >
          <Select options={toLabelOptions(PROCESS_TYPE_LABELS)} />
        </Form.Item>
        <Form.Item name="owner" label="负责人">
          <Input maxLength={64} allowClear />
        </Form.Item>
        <Form.Item
          name={lineageMode === "upstream" ? "input_table_ids" : "output_table_ids"}
          label={lineageMode === "upstream" ? "上游源表（Input）" : "下游目标表（Output）"}
          className="form-span-full"
          rules={[
            {
              validator: (_, value) => {
                if (!value || value.length === 0) {
                  return Promise.reject(
                    new Error(
                      lineageMode === "upstream"
                        ? "请选择至少一张上游源表"
                        : "请选择至少一张下游目标表",
                    ),
                  );
                }
                return Promise.resolve();
              },
            },
          ]}
        >
          <Select
            mode="multiple"
            labelInValue
            showSearch
            filterOption={false}
            onSearch={handleLineageTableSearch}
            placeholder={
              lineageMode === "upstream"
                ? "输入表名或中文名搜索上游源表"
                : "输入表名或中文名搜索下游目标表"
            }
            options={lineageTableOptions}
          />
        </Form.Item>
        <Form.Item name="description" label="描述说明" className="form-span-full">
          <Input.TextArea rows={2} maxLength={512} showCount />
        </Form.Item>
        <Form.Item name="sql_text" label="转换逻辑 SQL" className="form-span-full">
          <Input.TextArea rows={4} className="ingestion-ddl-area" />
        </Form.Item>
      </EntityModal>

      {/* 血缘任务详情 */}
      <Drawer
        title={processDetail?.name || "血缘任务详情"}
        open={processDrawerOpen}
        width={520}
        onClose={() => setProcessDrawerOpen(false)}
      >
        {processLoading ? (
          <PageLoading />
        ) : processDetail ? (
          <div className="td-process-detail">
            <div className="td-process-meta">
              <Tag className="ui-tone-purple">
                {PROCESS_TYPE_LABELS[processDetail.process_type] || processDetail.process_type}
              </Tag>
              <span className="ui-muted">负责人：{processDetail.owner || EMPTY_TEXT}</span>
            </div>
            <p className="td-process-desc">{processDetail.description || "暂无任务说明"}</p>
            <div>
              <div className="ui-section-label">上游输入表</div>
              <div className="td-process-tables">
                {processDetail.input_table_ids.length === 0
                  ? EMPTY_TEXT
                  : processDetail.input_table_ids.map((tid, idx) => (
                      <button
                        key={tid}
                        type="button"
                        className="td-process-table-chip"
                        onClick={() => {
                          setProcessDrawerOpen(false);
                          navigate(`/tables/${tid}?tab=lineage`);
                        }}
                      >
                        {processDetail.input_table_names[idx] || `#${tid}`}
                      </button>
                    ))}
              </div>
            </div>
            <div>
              <div className="ui-section-label">下游输出表</div>
              <div className="td-process-tables">
                {processDetail.output_table_ids.length === 0
                  ? EMPTY_TEXT
                  : processDetail.output_table_ids.map((tid, idx) => (
                      <button
                        key={tid}
                        type="button"
                        className="td-process-table-chip td-process-table-chip-out"
                        onClick={() => {
                          setProcessDrawerOpen(false);
                          navigate(`/tables/${tid}?tab=lineage`);
                        }}
                      >
                        {processDetail.output_table_names[idx] || `#${tid}`}
                      </button>
                    ))}
              </div>
            </div>
            <div>
              <div className="ui-section-label">转换逻辑 SQL</div>
              <pre className="td-code-box">{processDetail.sql_text || "-- 暂无 SQL --"}</pre>
            </div>
          </div>
        ) : null}
      </Drawer>
    </div>
  );
}
