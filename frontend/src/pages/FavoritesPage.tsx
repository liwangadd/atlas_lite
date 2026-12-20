import { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOutlined,
  BranchesOutlined,
  ClearOutlined,
  ColumnWidthOutlined,
  DatabaseOutlined,
  ExclamationCircleOutlined,
  ReloadOutlined,
  SearchOutlined,
  StarFilled,
  StarOutlined,
  TableOutlined,
  TagsOutlined,
} from "@ant-design/icons";
import { Button, Input, Modal, Pagination, Select, Skeleton, Tooltip } from "antd";
import { useNavigate } from "react-router-dom";
import { FavoriteListResponse, FavoriteRead } from "../api/types";
import { fetchFavorites, removeFavorite } from "../api/workspace";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { buildEntityPath } from "../utils/entityLinks";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import { ENTITY_TYPE_LABELS } from "../utils/metaOptions";

const PAGE_SIZE = 8;
const SEARCH_DEBOUNCE_MS = 300;

type SortKey = "recent" | "oldest" | "name";

const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: "recent", label: "最近收藏" },
  { value: "oldest", label: "最早收藏" },
  { value: "name", label: "按名称排序" },
];

const SORT_PARAMS: Record<SortKey, { sort_by: "created_at" | "name"; sort_order: "asc" | "desc" }> =
  {
    recent: { sort_by: "created_at", sort_order: "desc" },
    oldest: { sort_by: "created_at", sort_order: "asc" },
    name: { sort_by: "name", sort_order: "asc" },
  };

function renderEntityIcon(entityType: string) {
  switch (entityType) {
    case "table":
      return <TableOutlined />;
    case "column":
      return <ColumnWidthOutlined />;
    case "classification":
      return <TagsOutlined />;
    case "glossary_term":
      return <BookOutlined />;
    case "process":
      return <BranchesOutlined />;
    default:
      return <DatabaseOutlined />;
  }
}

export function FavoritesPage() {
  const navigate = useNavigate();
  const msg = useMessageApi();

  const [inputValue, setInputValue] = useState("");
  const [keyword, setKeyword] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("recent");
  const [page, setPage] = useState(1);
  const [reloadTick, setReloadTick] = useState(0);

  const [data, setData] = useState<FavoriteListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const cardRef = useRef<HTMLDivElement>(null);

  // ---------- 输入防抖：停止输入 300ms 后提交关键词到后端查询 ----------
  useEffect(() => {
    const next = inputValue.trim();
    if (next === keyword) return;
    const timer = window.setTimeout(() => {
      setKeyword(next);
      setPage(1);
    }, SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [inputValue, keyword]);

  // ---------- 收藏列表请求：搜索 / 类型筛选 / 排序 / 分页全部由后端执行 ----------
  // 条件变化时直接 abort 在途请求，避免旧请求继续占着后端做无效查询，也避免响应乱序覆盖。
  useEffect(() => {
    const controller = new AbortController();
    const sort = SORT_PARAMS[sortKey];
    setLoading(true);
    setError(null);
    fetchFavorites(
      {
        keyword: keyword || undefined,
        entity_type: typeFilter || undefined,
        sort_by: sort.sort_by,
        sort_order: sort.sort_order,
        page,
        page_size: PAGE_SIZE,
      },
      { signal: controller.signal },
    )
      .then((res) => {
        if (!controller.signal.aborted) setData(res);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setData(null);
        setError(getErrorMessage(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
    };
  }, [keyword, typeFilter, sortKey, page, reloadTick]);

  // 当前页因数据变化（如移除收藏）已超出总页数时回退到最后一页
  useEffect(() => {
    if (loading || !data || data.total === 0 || data.items.length > 0) return;
    const lastPage = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
    if (page > lastPage) setPage(lastPage);
  }, [loading, data, page]);

  const totalAll = useMemo(
    () => Object.values(data?.type_counts || {}).reduce((sum, count) => sum + count, 0),
    [data],
  );

  const typeCounts = useMemo(() => {
    const entries = Object.entries(data?.type_counts || {});
    entries.sort((a, b) => {
      if (b[1] !== a[1]) return b[1] - a[1];
      const labelA = ENTITY_TYPE_LABELS[a[0]] || a[0];
      const labelB = ENTITY_TYPE_LABELS[b[0]] || b[0];
      return labelA.localeCompare(labelB, "zh");
    });
    return entries;
  }, [data]);

  const hasActiveFilter = Boolean(keyword || typeFilter);

  const reload = () => setReloadTick((tick) => tick + 1);

  const commitSearch = () => {
    setKeyword(inputValue.trim());
    setPage(1);
  };

  const clearFilters = () => {
    setInputValue("");
    setKeyword("");
    setTypeFilter("");
    setPage(1);
  };

  const handlePageChange = (nextPage: number) => {
    setPage(nextPage);
    cardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  // ---------- 移除收藏 ----------
  const handleRemoveFavorite = (row: FavoriteRead) => {
    Modal.confirm({
      title: `移除收藏「${row.entity_name}」？`,
      content: row.note
        ? `备注：${row.note}。移除后可随时在该资产处重新收藏。`
        : "移除后该资产将从收藏列表移除，可随时重新收藏。",
      okText: "移除收藏",
      cancelText: "取消",
      okType: "danger",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await removeFavorite(row.id);
          msg.success(`已移除收藏「${row.entity_name}」`);
          if ((data?.items.length ?? 0) <= 1 && page > 1) {
            setPage(page - 1);
          } else {
            reload();
          }
        } catch (err) {
          msg.error(getErrorMessage(err));
          throw err;
        }
      },
    });
  };

  // ---------- 筛选工具条 ----------
  const renderToolbar = () => (
    <div className="fav-toolbar">
      <div className="fav-toolbar-row">
        <Input
          className="fav-search-input"
          prefix={<SearchOutlined className="ui-muted" />}
          placeholder="搜索收藏名称、副标题、备注或类型"
          aria-label="搜索收藏"
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onPressEnter={commitSearch}
          allowClear
        />
        <Select<SortKey>
          className="fav-sort-select"
          value={sortKey}
          options={SORT_OPTIONS}
          onChange={(value) => {
            setSortKey(value);
            setPage(1);
          }}
          aria-label="收藏排序方式"
        />
      </div>
      <div className="fav-toolbar-row fav-chip-row">
        <div className="search-scope-chips fav-type-chips" role="group" aria-label="按资产类型筛选">
          <button
            type="button"
            className={`search-scope-chip ${!typeFilter ? "search-scope-chip-active" : ""}`}
            aria-pressed={!typeFilter}
            onClick={() => {
              setTypeFilter("");
              setPage(1);
            }}
          >
            <span>全部</span>
            <span className="fav-chip-count">{totalAll}</span>
          </button>
          {typeCounts.map(([type, count]) => (
            <button
              key={type}
              type="button"
              className={`search-scope-chip ${
                typeFilter === type ? "search-scope-chip-active" : ""
              }`}
              aria-pressed={typeFilter === type}
              onClick={() => {
                setTypeFilter(typeFilter === type ? "" : type);
                setPage(1);
              }}
            >
              <span>{ENTITY_TYPE_LABELS[type] || type}</span>
              <span className="fav-chip-count">{count}</span>
            </button>
          ))}
        </div>
        {hasActiveFilter ? (
          <Button
            type="link"
            size="small"
            className="fav-clear-filter"
            icon={<ClearOutlined />}
            onClick={clearFilters}
          >
            清除筛选
          </Button>
        ) : null}
      </div>
    </div>
  );

  // ---------- 正文：加载态 / 错误态 / 空态 / 列表 + 分页 ----------
  const renderBody = () => {
    if (loading && !data) {
      return (
        <div className="fav-skeleton-list" aria-busy="true">
          {[0, 1, 2, 3].map((idx) => (
            <div className="fav-skeleton-card" key={idx}>
              <Skeleton
                active
                avatar={{ shape: "square", size: 36 }}
                title={{ width: "42%" }}
                paragraph={{ rows: 2, width: ["76%", "46%"] }}
              />
            </div>
          ))}
        </div>
      );
    }

    if (error) {
      return (
        <div className="fav-state-error">
          <PageEmpty
            icon={<ExclamationCircleOutlined />}
            title="收藏列表加载失败"
            description={error}
            extra={
              <Button icon={<ReloadOutlined />} onClick={reload}>
                重新加载
              </Button>
            }
          />
        </div>
      );
    }

    if (!data) return null;

    if (totalAll === 0) {
      return (
        <PageEmpty
          icon={<StarOutlined />}
          title="暂无收藏资产"
          description="在资产目录或表详情页点击星标，即可将常用资产收进这里"
          extra={
            <Button type="primary" icon={<DatabaseOutlined />} onClick={() => navigate("/catalog")}>
              前往资产目录
            </Button>
          }
        />
      );
    }

    if (data.items.length === 0) {
      const activeTypeLabel = typeFilter ? ENTITY_TYPE_LABELS[typeFilter] || typeFilter : "";
      let description = "";
      if (keyword && activeTypeLabel) {
        description = `没有与「${keyword}」匹配的${activeTypeLabel}收藏资产，可尝试更短的关键词、切换类型或清除筛选`;
      } else if (keyword) {
        description = `没有与「${keyword}」匹配的收藏资产，可尝试更短的关键词或清除筛选`;
      } else {
        description = `当前没有「${activeTypeLabel}」类型的收藏资产，可切换其他类型或清除筛选`;
      }
      return (
        <PageEmpty
          icon={<SearchOutlined />}
          title="没有匹配的收藏资产"
          description={description}
          extra={
            <Button icon={<ClearOutlined />} onClick={clearFilters}>
              清除筛选条件
            </Button>
          }
        />
      );
    }

    return (
      <div className={loading ? "fav-results-refreshing" : undefined} aria-busy={loading}>
        <div className="fav-list">
          {data.items.map((row) => (
            <div className="fav-item" key={row.id}>
              <span className={`fav-entity-icon fav-entity-icon-${row.entity_type} fav-item-icon`}>
                {renderEntityIcon(row.entity_type)}
              </span>
              <div className="fav-item-main">
                <div className="fav-item-title-row">
                  <button
                    type="button"
                    className="fav-item-title"
                    onClick={() => navigate(buildEntityPath(row.entity_type, row.entity_id))}
                  >
                    {row.entity_name}
                  </button>
                  <span className="atlas-tag-badge atlas-tag-badge-slate fav-item-type">
                    {ENTITY_TYPE_LABELS[row.entity_type] || row.entity_type}
                  </span>
                </div>
                <div className="fav-item-sub">{row.subtitle || EMPTY_TEXT}</div>
                {row.note ? <div className="fav-item-note">备注：{row.note}</div> : null}
                <div className="fav-item-meta">收藏于 {formatDateTime(row.created_at)}</div>
              </div>
              <Tooltip title="移除收藏">
                <Button
                  type="text"
                  size="small"
                  className="fav-item-remove"
                  aria-label={`移除收藏 ${row.entity_name}`}
                  icon={<StarFilled />}
                  onClick={() => handleRemoveFavorite(row)}
                />
              </Tooltip>
            </div>
          ))}
        </div>
        {data.total > PAGE_SIZE ? (
          <div className="fav-pagination">
            <Pagination
              current={data.page}
              pageSize={data.page_size}
              total={data.total}
              showSizeChanger={false}
              showTotal={(totalCount) => `共 ${totalCount} 条`}
              onChange={handlePageChange}
            />
          </div>
        ) : null}
      </div>
    );
  };

  const showToolbar = !error && Boolean(data) && totalAll > 0;

  return (
    <div className="page-shell">
      <PageHeader
        title="我的收藏"
        extra={
          <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
            刷新
          </Button>
        }
      />

      <div className="ui-card fav-card" ref={cardRef}>
        <div className="fav-card-head">
          <div className="fav-card-head-left">
            <h2 className="ui-card-title">收藏资产</h2>
            {data && !error ? (
              <span className="fav-card-summary">
                {hasActiveFilter ? (
                  <>
                    筛出 <strong className="fav-card-summary-count">{data.total}</strong> / 共{" "}
                    {totalAll} 项
                  </>
                ) : (
                  <>
                    共 <strong className="fav-card-summary-count">{totalAll}</strong> 项
                  </>
                )}
              </span>
            ) : null}
            {loading && data ? <span className="fav-card-refreshing">更新中…</span> : null}
          </div>
          <span className="fav-card-hint">在资产目录或表详情页点击星标维护收藏</span>
        </div>
        {showToolbar ? renderToolbar() : null}
        <div className="fav-card-body">{renderBody()}</div>
      </div>
    </div>
  );
}
