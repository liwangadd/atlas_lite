import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AppstoreOutlined,
  CloudUploadOutlined,
  DatabaseOutlined,
  FilterOutlined,
  FolderOpenOutlined,
  FolderOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
  StarFilled,
  StarOutlined,
  TableOutlined,
  TagsOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";
import { Button, Drawer, Form, Input, Segmented, Select, Table, Tag, Tooltip, Tree } from "antd";
import type { DataNode } from "antd/lib/tree";
import { useNavigate } from "react-router-dom";
import {
  createDatabase,
  createDataSource,
  createTable,
  fetchCatalogOverview,
  fetchCatalogTree,
  fetchTables,
} from "../api/catalog";
import {
  CatalogTreeNode,
  ClassificationRead,
  DatabaseRead,
  DataSourceRead,
  TableListItem,
} from "../api/types";
import { toggleFavorite } from "../api/workspace";
import { useAccess } from "../app/accessContextValue";
import { EntityModal } from "../components/EntityModal";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import { DATA_SOURCE_LABELS, TABLE_TYPE_LABELS, toLabelOptions } from "../utils/metaOptions";
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from "../utils/pagination";

type ViewMode = "table" | "card";
type NavMode = "tree" | "class";

/** 将懒加载得到的子节点挂到指定父节点上，并同步叶节点标记。 */
function attachTreeChildren(
  nodes: CatalogTreeNode[],
  parentKey: string,
  children: CatalogTreeNode[],
): CatalogTreeNode[] {
  return nodes.map((node) => {
    if (node.key === parentKey) {
      return { ...node, children, has_children: children.length > 0 };
    }
    if (node.children.length === 0) return node;
    return {
      ...node,
      children: attachTreeChildren(node.children, parentKey, children),
    };
  });
}

export function CatalogPage() {
  const navigate = useNavigate();
  const { canEdit } = useAccess();
  const msg = useMessageApi();

  const [treeRaw, setTreeRaw] = useState<CatalogTreeNode[]>([]);
  const [dataSources, setDataSources] = useState<DataSourceRead[]>([]);
  const [databases, setDatabases] = useState<DatabaseRead[]>([]);
  const [classifications, setClassifications] = useState<ClassificationRead[]>([]);

  const [selectedDsId, setSelectedDsId] = useState<number | undefined>();
  const [selectedDbId, setSelectedDbId] = useState<number | undefined>();
  const [keyword, setKeyword] = useState("");
  const [tableType, setTableType] = useState<string | null>(null);
  const [clsFilter, setClsFilter] = useState<number | null>(null);

  const [tables, setTables] = useState<TableListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [searchNonce, setSearchNonce] = useState(0);
  const [loading, setLoading] = useState(false);
  const tablesRequestSeqRef = useRef(0);

  const [viewMode, setViewMode] = useState<ViewMode>("table");
  const [navMode, setNavMode] = useState<NavMode>("tree");
  const [navDrawerOpen, setNavDrawerOpen] = useState(false);
  // 进入页面（刷新或从其它页面跳转）时目录树保持全折叠；懒加载子节点由展开操作按需拉取。
  const [expandedKeys, setExpandedKeys] = useState<React.Key[]>([]);
  const [loadedKeys, setLoadedKeys] = useState<React.Key[]>([]);
  // 懒加载子节点缓存与在途请求：桌面面板与移动抽屉可能同时挂载两份 Tree，
  // 且 StrictMode 下 rc-tree 的内部更新函数会执行两次，这里按节点 key 合并请求。
  const treeChildrenCacheRef = useRef<Map<string, CatalogTreeNode[]>>(new Map());
  const treeChildrenInflightRef = useRef<Map<string, Promise<CatalogTreeNode[]>>>(new Map());
  const treeLoadEpochRef = useRef(0);

  const [dsModal, setDsModal] = useState(false);
  const [dbModal, setDbModal] = useState(false);
  const [tblModal, setTblModal] = useState(false);
  const [dsForm] = Form.useForm();
  const [dbForm] = Form.useForm();
  const [tblForm] = Form.useForm();

  const loadMeta = useCallback(async () => {
    try {
      const overview = await fetchCatalogOverview();
      setTreeRaw(overview.tree_roots);
      // 根节点重拉后清空已加载标记：仍处于展开状态的节点会被 Tree 自动按需重新加载
      treeLoadEpochRef.current += 1;
      treeChildrenCacheRef.current.clear();
      treeChildrenInflightRef.current.clear();
      setLoadedKeys([]);
      setDataSources(overview.data_sources);
      setDatabases(overview.databases);
      setClassifications(overview.classifications);
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  }, [msg]);

  const loadTreeChildren = useCallback(
    async (node: DataNode) => {
      const key = String(node.key);
      const epoch = treeLoadEpochRef.current;

      const cached = treeChildrenCacheRef.current.get(key);
      if (cached) {
        setTreeRaw((prev) => attachTreeChildren(prev, key, cached));
        return;
      }

      let request = treeChildrenInflightRef.current.get(key);
      if (!request) {
        request = fetchCatalogTree(key)
          .then((children) => {
            if (epoch === treeLoadEpochRef.current) {
              treeChildrenCacheRef.current.set(key, children);
            }
            return children;
          })
          .catch((err) => {
            if (epoch === treeLoadEpochRef.current) {
              msg.error(getErrorMessage(err));
            }
            throw err;
          })
          .finally(() => {
            if (treeChildrenInflightRef.current.get(key) === request) {
              treeChildrenInflightRef.current.delete(key);
            }
          });
        treeChildrenInflightRef.current.set(key, request);
      }

      try {
        const children = await request;
        if (epoch !== treeLoadEpochRef.current) {
          throw new Error("stale tree load");
        }
        setTreeRaw((prev) => attachTreeChildren(prev, key, children));
      } catch (err) {
        if (epoch === treeLoadEpochRef.current) {
          setExpandedKeys((prev) => prev.filter((item) => item !== key));
        }
        throw err;
      }
    },
    [msg],
  );

  const loadTables = useCallback(
    async (targetPage: number) => {
      const seq = tablesRequestSeqRef.current + 1;
      tablesRequestSeqRef.current = seq;
      setLoading(true);
      try {
        const res = await fetchTables({
          page: targetPage,
          page_size: pageSize,
          data_source_id: selectedDsId,
          database_id: selectedDbId,
          table_type: tableType || undefined,
          classification_id: clsFilter || undefined,
          keyword: keyword.trim() || undefined,
        });
        if (seq !== tablesRequestSeqRef.current) return;
        setTables(res.items);
        setTotal(res.total);
      } catch (err) {
        if (seq === tablesRequestSeqRef.current) {
          msg.error(getErrorMessage(err));
        }
      } finally {
        if (seq === tablesRequestSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [selectedDsId, selectedDbId, tableType, clsFilter, keyword, pageSize, msg],
  );

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  useEffect(() => {
    void loadTables(page);
  }, [loadTables, page, searchNonce]);

  const treeData: DataNode[] = useMemo(() => {
    const mapNode = (node: CatalogTreeNode): DataNode => {
      const icon =
        node.node_type === "data_source" ? (
          <DatabaseOutlined />
        ) : node.node_type === "database" ? (
          <FolderOutlined />
        ) : (
          <TableOutlined />
        );
      const badge =
        node.node_type === "table" ? null : (
          <span className="catalog-nav-count">{node.table_count}</span>
        );
      return {
        key: node.key,
        title: (
          <span className="catalog-tree-title-row">
            <span>{node.title}</span>
            {node.node_type === "table" && node.subtitle ? (
              <span className="catalog-tree-cn">{node.subtitle}</span>
            ) : null}
            {badge}
          </span>
        ),
        icon,
        isLeaf: !node.has_children,
        children: node.children.length > 0 ? node.children.map(mapNode) : undefined,
      };
    };
    return treeRaw.map(mapNode);
  }, [treeRaw]);

  const selectedTreeKeys = useMemo(() => {
    if (selectedDbId) return [`database:${selectedDbId}`];
    if (selectedDsId) return [`data_source:${selectedDsId}`];
    return [];
  }, [selectedDbId, selectedDsId]);

  const activeFilterChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; clear: () => void }> = [];
    const ds = dataSources.find((d) => d.id === selectedDsId);
    const db = databases.find((d) => d.id === selectedDbId);
    const cls = classifications.find((c) => c.id === clsFilter);
    if (selectedDsId) {
      chips.push({
        key: "ds",
        label: `数据源：${ds?.name ?? selectedDsId}`,
        clear: () => {
          setSelectedDsId(undefined);
          setSelectedDbId(undefined);
          setPage(1);
        },
      });
    }
    if (selectedDbId) {
      chips.push({
        key: "db",
        label: `数据库：${db?.name ?? selectedDbId}`,
        clear: () => {
          setSelectedDbId(undefined);
          setPage(1);
        },
      });
    }
    if (tableType) {
      chips.push({
        key: "type",
        label: `类型：${TABLE_TYPE_LABELS[tableType] || tableType}`,
        clear: () => {
          setTableType(null);
          setPage(1);
        },
      });
    }
    if (clsFilter) {
      chips.push({
        key: "cls",
        label: `分类：${cls?.name ?? clsFilter}`,
        clear: () => {
          setClsFilter(null);
          setPage(1);
        },
      });
    }
    if (keyword.trim()) {
      chips.push({
        key: "keyword",
        label: `关键词：${keyword.trim()}`,
        clear: () => {
          setKeyword("");
          setPage(1);
        },
      });
    }
    return chips;
  }, [
    selectedDsId,
    selectedDbId,
    tableType,
    clsFilter,
    keyword,
    dataSources,
    databases,
    classifications,
  ]);

  const resetFilters = () => {
    setSelectedDsId(undefined);
    setSelectedDbId(undefined);
    setTableType(null);
    setClsFilter(null);
    setKeyword("");
    setPage(1);
  };

  const handleTreeSelect = (keys: React.Key[]) => {
    const key = String(keys[0] || "");
    if (!key) {
      setSelectedDsId(undefined);
      setSelectedDbId(undefined);
      setPage(1);
      return;
    }
    const [type, rawId] = key.split(":");
    const id = Number(rawId);
    if (type === "table") {
      navigate(`/tables/${id}`);
      return;
    }
    if (type === "data_source") {
      setSelectedDsId(id);
      setSelectedDbId(undefined);
    } else if (type === "database") {
      setSelectedDbId(id);
    }
    setPage(1);
    setNavDrawerOpen(false);
  };

  const handleFav = async (item: TableListItem) => {
    try {
      const res = await toggleFavorite({ entity_type: "table", entity_id: item.id });
      msg.success(res.favorited ? "已加入收藏夹" : "已取消收藏");
      void loadTables(page);
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  };

  const openDetail = (id: number) => navigate(`/tables/${id}`);

  const renderTags = (row: TableListItem, limit = 3) =>
    row.tags.length === 0 ? (
      <span className="ui-muted">{EMPTY_TEXT}</span>
    ) : (
      <div className="ui-tag-flow">
        {row.tags.slice(0, limit).map((tg) => (
          <TagBadge
            key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
            name={tg.classification_name}
            color={tg.color}
            source={tg.source}
            path={tg.propagation_path}
            blocked={tg.blocked}
          />
        ))}
        {row.tags.length > limit ? (
          <span className="ui-muted" style={{ fontSize: 12 }}>
            +{row.tags.length - limit}
          </span>
        ) : null}
      </div>
    );

  const favButton = (row: TableListItem) => (
    <Tooltip title={row.is_favorited ? "取消收藏" : "收藏"}>
      <Button
        type="text"
        size="small"
        aria-label={row.is_favorited ? "取消收藏" : "收藏"}
        icon={
          row.is_favorited ? (
            <StarFilled style={{ color: "var(--ui-warning)" }} />
          ) : (
            <StarOutlined />
          )
        }
        onClick={() => void handleFav(row)}
      />
    </Tooltip>
  );

  const columns = [
    {
      title: "数据表",
      dataIndex: "name",
      key: "name",
      width: 260,
      render: (_: unknown, row: TableListItem) => (
        <div className="catalog-asset-cell">
          <span className="catalog-asset-icon">
            <TableOutlined />
          </span>
          <div className="catalog-asset-cell-main">
            <div className="catalog-asset-name-row">
              <span className="catalog-asset-name" onClick={() => openDetail(row.id)}>
                {row.name}
              </span>
              {row.display_name ? (
                <Tooltip title={row.display_name}>
                  <span className="catalog-table-cn">{row.display_name}</span>
                </Tooltip>
              ) : null}
            </div>
            <div className="catalog-asset-path">
              {DATA_SOURCE_LABELS[row.source_type] || row.data_source_name} / {row.database_name}
            </div>
          </div>
        </div>
      ),
    },
    {
      title: "类型",
      dataIndex: "table_type",
      key: "table_type",
      width: 96,
      render: (val: string) => <Tag>{TABLE_TYPE_LABELS[val] || val}</Tag>,
    },
    {
      title: "分类标签（含传播）",
      key: "tags",
      width: 240,
      render: (_: unknown, row: TableListItem) => renderTags(row),
    },
    {
      title: "负责人",
      dataIndex: "owner",
      key: "owner",
      width: 96,
      render: (val?: string | null) => val || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "更新时间",
      dataIndex: "updated_at",
      key: "updated_at",
      width: 140,
      render: (val: string) => formatDateTime(val),
    },
    {
      title: "操作",
      key: "actions",
      width: 64,
      render: (_: unknown, row: TableListItem) => favButton(row),
    },
  ];

  const totalTables = useMemo(
    () => treeRaw.reduce((sum, node) => sum + node.table_count, 0),
    [treeRaw],
  );

  const renderNavPanel = () => (
    <>
      <div className="catalog-nav-head">
        <Segmented
          size="small"
          value={navMode}
          onChange={(v) => setNavMode(v as NavMode)}
          options={[
            { label: "目录结构", value: "tree", icon: <FolderOutlined /> },
            { label: "分类标签", value: "class", icon: <TagsOutlined /> },
          ]}
          className="catalog-nav-segment"
        />
        <Tooltip title="刷新目录">
          <Button
            type="text"
            size="small"
            aria-label="刷新目录"
            icon={<ReloadOutlined />}
            onClick={() => void loadMeta()}
          />
        </Tooltip>
      </div>

      <div className="catalog-nav-body" hidden={navMode !== "tree"}>
        <button
          type="button"
          className={`catalog-nav-all ${selectedDsId === undefined && selectedDbId === undefined ? "is-active" : ""}`}
          onClick={() => {
            setSelectedDsId(undefined);
            setSelectedDbId(undefined);
            setPage(1);
            setNavDrawerOpen(false);
          }}
        >
          <span className="catalog-nav-all-icon">
            <FolderOpenOutlined />
          </span>
          <span className="catalog-nav-all-label">全部数据表</span>
          <span className="catalog-nav-count">{totalTables}</span>
        </button>
        <Tree
          showIcon
          treeData={treeData}
          expandedKeys={expandedKeys}
          onExpand={(keys) => setExpandedKeys(keys)}
          loadedKeys={loadedKeys}
          onLoad={(keys) => setLoadedKeys(keys)}
          loadData={loadTreeChildren}
          selectedKeys={selectedTreeKeys}
          onSelect={handleTreeSelect}
        />
      </div>

      <div className="catalog-nav-body catalog-class-list" hidden={navMode !== "class"}>
        <button
          type="button"
          className={`catalog-class-item ${clsFilter === null ? "is-active" : ""}`}
          onClick={() => {
            setClsFilter(null);
            setPage(1);
            setNavDrawerOpen(false);
          }}
        >
          <span className="catalog-class-item-label">全部标签</span>
          <span className="catalog-class-item-count">{classifications.length}</span>
        </button>
        {classifications.map((c) => (
          <button
            type="button"
            key={c.id}
            className={`catalog-class-item ${clsFilter === c.id ? "is-active" : ""}`}
            onClick={() => {
              setClsFilter(c.id);
              setPage(1);
              setNavDrawerOpen(false);
            }}
          >
            <span
              className="catalog-class-dot"
              style={{ background: `var(--ui-tag-${c.color}-text, var(--ui-brand-5))` }}
            />
            <span className="catalog-class-item-label">{c.name}</span>
            <span className="catalog-class-item-count">{c.attached_count}</span>
          </button>
        ))}
        {classifications.length === 0 ? (
          <div className="catalog-nav-empty">暂无分类标签</div>
        ) : null}
      </div>
    </>
  );

  return (
    <div className="page-shell">
      <PageHeader
        title="资产目录"
        extra={
          <>
            <Button icon={<CloudUploadOutlined />} onClick={() => navigate("/ingestion")}>
              DDL 导入
            </Button>
            <Button icon={<StarOutlined />} onClick={() => navigate("/favorites")}>
              我的收藏
            </Button>
            {canEdit ? (
              <>
                <Button icon={<PlusOutlined />} onClick={() => setDsModal(true)}>
                  新建数据源
                </Button>
                <Button icon={<PlusOutlined />} onClick={() => setDbModal(true)}>
                  新建数据库
                </Button>
                <Button type="primary" icon={<PlusOutlined />} onClick={() => setTblModal(true)}>
                  新建表
                </Button>
              </>
            ) : null}
          </>
        }
      />

      <div className="catalog-overview" aria-label="资产规模概览">
        <div className="catalog-overview-item">
          <span className="catalog-overview-icon is-brand">
            <DatabaseOutlined />
          </span>
          <div className="catalog-overview-text">
            <span className="catalog-overview-value">{dataSources.length}</span>
            <span className="catalog-overview-label">数据源</span>
          </div>
        </div>
        <div className="catalog-overview-item">
          <span className="catalog-overview-icon is-success">
            <FolderOutlined />
          </span>
          <div className="catalog-overview-text">
            <span className="catalog-overview-value">{databases.length}</span>
            <span className="catalog-overview-label">数据库</span>
          </div>
        </div>
        <div className="catalog-overview-item">
          <span className="catalog-overview-icon is-purple">
            <TableOutlined />
          </span>
          <div className="catalog-overview-text">
            <span className="catalog-overview-value">{totalTables}</span>
            <span className="catalog-overview-label">数据表</span>
          </div>
        </div>
        <div className="catalog-overview-item">
          <span className="catalog-overview-icon is-warning">
            <TagsOutlined />
          </span>
          <div className="catalog-overview-text">
            <span className="catalog-overview-value">{classifications.length}</span>
            <span className="catalog-overview-label">分类标签</span>
          </div>
        </div>
      </div>

      <div className="catalog-layout">
        <div className="ui-card catalog-tree-panel">{renderNavPanel()}</div>

        <div className="ui-card catalog-browser">
          <div className="catalog-search-area">
            <div className="catalog-search-row">
              <Input
                className="catalog-search-input"
                prefix={<SearchOutlined className="ui-muted" />}
                placeholder="搜索表名、展示名或描述"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onPressEnter={() => {
                  setPage(1);
                  setSearchNonce((n) => n + 1);
                }}
                allowClear
              />
              <Select
                className="catalog-filter-select"
                placeholder="表类型"
                allowClear
                value={tableType}
                options={toLabelOptions(TABLE_TYPE_LABELS)}
                onChange={(v) => {
                  setTableType(v ?? null);
                  setPage(1);
                }}
              />
              <Select
                className="catalog-filter-select"
                placeholder="分类标签"
                allowClear
                value={clsFilter}
                options={classifications.map((c) => ({ value: c.id, label: c.name }))}
                onChange={(v) => {
                  setClsFilter(v ?? null);
                  setPage(1);
                }}
              />
              <Button
                className="catalog-mobile-filter-btn"
                icon={<FilterOutlined />}
                onClick={() => setNavDrawerOpen(true)}
              >
                分类
              </Button>
            </div>

            <div className="catalog-filter-meta">
              <div className="catalog-chips">
                {activeFilterChips.map((chip) => (
                  <button
                    type="button"
                    key={chip.key}
                    className="catalog-chip"
                    onClick={chip.clear}
                  >
                    <span>{chip.label}</span>
                    <span className="catalog-chip-close">×</span>
                  </button>
                ))}
                {activeFilterChips.length > 0 ? (
                  <Button type="link" size="small" onClick={resetFilters}>
                    清除全部
                  </Button>
                ) : (
                  <span className="catalog-filter-hint">
                    <FilterOutlined /> 选择左侧目录或使用上方条件缩小范围
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="catalog-toolbar">
            <div className="catalog-toolbar-stat">
              <span className="catalog-result-count">共 {total} 张表</span>
              {activeFilterChips.length > 0 ? (
                <span className="catalog-result-scope">· 当前为筛选结果</span>
              ) : null}
            </div>
            <Segmented
              size="small"
              value={viewMode}
              onChange={(v) => setViewMode(v as ViewMode)}
              options={[
                { label: "", value: "table", icon: <UnorderedListOutlined /> },
                { label: "", value: "card", icon: <AppstoreOutlined /> },
              ]}
              className="catalog-view-switch"
            />
          </div>

          {viewMode === "table" ? (
            <div className="catalog-table-wrap">
              <Table
                rowKey="id"
                loading={loading}
                columns={columns}
                dataSource={tables}
                scroll={{ x: "max-content" }}
                pagination={{
                  current: page,
                  pageSize,
                  total,
                  showSizeChanger: true,
                  pageSizeOptions: PAGE_SIZE_OPTIONS,
                  showTotal: (t) => `共 ${t} 张表`,
                  onChange: (p, size) => {
                    setPage(p);
                    setPageSize(size);
                  },
                }}
              />
            </div>
          ) : (
            <div className="catalog-card-view">
              {tables.length === 0 && !loading ? (
                <PageEmpty title="没有匹配的数据表" description="尝试调整搜索词或筛选条件" />
              ) : (
                <div className="catalog-card-grid">
                  {tables.map((row) => (
                    <div className="catalog-asset-card" key={row.id}>
                      <div className="catalog-card-top">
                        <span className="catalog-asset-icon">
                          <TableOutlined />
                        </span>
                        <span className="catalog-card-type">
                          {TABLE_TYPE_LABELS[row.table_type] || row.table_type}
                        </span>
                        <span className="catalog-card-fav">{favButton(row)}</span>
                      </div>
                      <div className="catalog-card-name" onClick={() => openDetail(row.id)}>
                        {row.name}
                      </div>
                      {row.display_name ? (
                        <div className="catalog-card-display">
                          <span className="catalog-table-cn">{row.display_name}</span>
                        </div>
                      ) : null}
                      <div className="catalog-card-desc">
                        {row.description || <span className="ui-muted">暂无描述</span>}
                      </div>
                      <div className="catalog-card-tags">{renderTags(row, 2)}</div>
                      <div className="catalog-card-foot">
                        <span className="catalog-card-path">
                          {row.data_source_name} / {row.database_name}
                        </span>
                        <span className="catalog-card-time">{formatDateTime(row.updated_at)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
              <div className="catalog-card-pagination">
                <Button
                  size="small"
                  disabled={page <= 1 || loading}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  上一页
                </Button>
                <span className="catalog-page-indicator">
                  {page} / {Math.max(1, Math.ceil(total / pageSize))}
                </span>
                <Button
                  size="small"
                  disabled={page >= Math.ceil(total / pageSize) || loading}
                  onClick={() => setPage((p) => p + 1)}
                >
                  下一页
                </Button>
                <Select
                  size="small"
                  className="catalog-page-size-select"
                  value={pageSize}
                  onChange={(size) => {
                    setPageSize(size);
                    setPage(1);
                  }}
                  options={PAGE_SIZE_OPTIONS.map((size) => ({
                    value: size,
                    label: `${size} 条/页`,
                  }))}
                />
              </div>
            </div>
          )}
        </div>
      </div>

      <Drawer
        title="分类导航"
        placement="left"
        width={280}
        open={navDrawerOpen}
        onClose={() => setNavDrawerOpen(false)}
        className="catalog-nav-drawer"
      >
        {renderNavPanel()}
      </Drawer>

      {/* 新建数据源 */}
      <EntityModal
        open={dsModal}
        title="新建数据源"
        icon={<DatabaseOutlined />}
        tone="brand"
        form={dsForm}
        initialValues={{ source_type: "mysql" }}
        okText="创建数据源"
        onCancel={() => setDsModal(false)}
        onFinish={async (vals) => {
          try {
            await createDataSource(vals);
            msg.success("数据源创建成功");
            setDsModal(false);
            void loadMeta();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="name"
          label="数据源名称"
          rules={[
            { required: true, whitespace: true, message: "请输入数据源名称" },
            { max: 128, message: "名称最多 128 个字符" },
          ]}
        >
          <Input placeholder="例如 prod_mysql_orders" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="source_type"
          label="数据源类型"
          rules={[{ required: true, message: "请选择数据源类型" }]}
        >
          <Select options={toLabelOptions(DATA_SOURCE_LABELS)} placeholder="请选择数据库类型" />
        </Form.Item>
        <Form.Item
          name="cluster_name"
          label="集群 / 环境"
          rules={[{ max: 128, message: "最多 128 个字符" }]}
        >
          <Input placeholder="例如 prod-hz-a" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item name="owner" label="负责人" rules={[{ max: 64, message: "最多 64 个字符" }]}>
          <Input placeholder="输入姓名或工号" maxLength={64} allowClear />
        </Form.Item>
        <Form.Item name="description" label="描述" className="form-span-full">
          <Input.TextArea
            rows={3}
            maxLength={512}
            showCount
            placeholder="补充连接用途、覆盖范围或注意事项"
          />
        </Form.Item>
      </EntityModal>

      {/* 新建数据库 */}
      <EntityModal
        open={dbModal}
        title="新建数据库"
        icon={<FolderOutlined />}
        tone="success"
        form={dbForm}
        okText="创建数据库"
        onCancel={() => setDbModal(false)}
        onFinish={async (vals) => {
          try {
            await createDatabase(vals);
            msg.success("数据库创建成功");
            setDbModal(false);
            void loadMeta();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="data_source_id"
          label="所属数据源"
          className="form-span-full"
          rules={[{ required: true, message: "请选择所属数据源" }]}
        >
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="输入关键字搜索数据源"
            options={dataSources.map((d) => ({ value: d.id, label: d.name }))}
          />
        </Form.Item>
        <Form.Item
          name="name"
          label="数据库名"
          rules={[
            { required: true, whitespace: true, message: "请输入数据库名" },
            { max: 128, message: "最多 128 个字符" },
          ]}
        >
          <Input placeholder="例如 ods" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="display_name"
          label="中文展示名"
          rules={[{ max: 128, message: "最多 128 个字符" }]}
        >
          <Input placeholder="例如：贴源明细库" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item name="owner" label="负责人" rules={[{ max: 64, message: "最多 64 个字符" }]}>
          <Input placeholder="输入姓名或工号" maxLength={64} allowClear />
        </Form.Item>
        <Form.Item name="description" label="描述" className="form-span-full">
          <Input.TextArea
            rows={3}
            maxLength={512}
            showCount
            placeholder="补充该数据库的用途、数据范围或维护说明"
          />
        </Form.Item>
      </EntityModal>

      {/* 新建表 */}
      <EntityModal
        open={tblModal}
        title="新建数据表"
        icon={<TableOutlined />}
        tone="purple"
        form={tblForm}
        initialValues={{ table_type: "table" }}
        okText="创建并配置字段"
        onCancel={() => setTblModal(false)}
        onFinish={async (vals) => {
          try {
            const created = await createTable({ ...vals, columns: [] });
            msg.success("表创建成功，正在进入详情页补充字段");
            setTblModal(false);
            navigate(`/tables/${created.id}`);
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="database_id"
          label="所属数据库"
          className="form-span-full"
          rules={[{ required: true, message: "请选择所属数据库" }]}
        >
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="输入关键字搜索数据库"
            options={databases.map((d) => ({
              value: d.id,
              label: `${d.data_source_name} / ${d.name}`,
            }))}
          />
        </Form.Item>
        <Form.Item
          name="name"
          label="表名"
          rules={[
            { required: true, whitespace: true, message: "请输入表名" },
            { max: 128, message: "最多 128 个字符" },
          ]}
        >
          <Input placeholder="例如 dwd_order_detail" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="display_name"
          label="中文展示名"
          rules={[{ max: 128, message: "最多 128 个字符" }]}
        >
          <Input placeholder="例如：交易订单明细表" maxLength={128} allowClear />
        </Form.Item>
        <Form.Item
          name="table_type"
          label="表类型"
          rules={[{ required: true, message: "请选择表类型" }]}
        >
          <Select options={toLabelOptions(TABLE_TYPE_LABELS)} placeholder="请选择表类型" />
        </Form.Item>
        <Form.Item name="owner" label="负责人" rules={[{ max: 64, message: "最多 64 个字符" }]}>
          <Input placeholder="输入姓名或工号" maxLength={64} allowClear />
        </Form.Item>
        <Form.Item name="description" label="描述" className="form-span-full">
          <Input.TextArea
            rows={3}
            maxLength={512}
            showCount
            placeholder="说明表的业务含义、数据粒度与更新频率"
          />
        </Form.Item>
      </EntityModal>
    </div>
  );
}
