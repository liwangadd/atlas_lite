import { useCallback, useEffect, useState } from "react";
import { Button, Modal, Table, Tabs, Tag } from "antd";
import { DeleteOutlined, SearchOutlined, StarFilled } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import {
  deleteSavedSearch,
  fetchFavorites,
  fetchSavedSearches,
  removeFavorite,
} from "../api/workspace";
import { FavoriteRead, SavedSearchRead } from "../api/types";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import { ENTITY_TYPE_LABELS } from "../utils/metaOptions";

function buildSearchPath(saved: SavedSearchRead): string {
  const qs = new URLSearchParams();
  if (saved.keyword) qs.set("keyword", saved.keyword);
  const filters = saved.filters_json || {};
  for (const key of ["entity_type", "source_type", "classification_id", "owner"]) {
    const val = filters[key];
    if (val !== undefined && val !== null && `${val}` !== "") {
      qs.set(key, String(val));
    }
  }
  const q = qs.toString();
  return q ? `/search?${q}` : "/search";
}

export function FavoritesPage() {
  const navigate = useNavigate();
  const msg = useMessageApi();

  const [favorites, setFavorites] = useState<FavoriteRead[]>([]);
  const [savedSearches, setSavedSearches] = useState<SavedSearchRead[]>([]);
  const [loading, setLoading] = useState(true);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [favs, saves] = await Promise.all([fetchFavorites(), fetchSavedSearches()]);
      setFavorites(favs);
      setSavedSearches(saves);
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [msg]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const openFavorite = (row: FavoriteRead) => {
    if (row.entity_type === "table") navigate(`/tables/${row.entity_id}`);
    else if (row.entity_type === "classification") navigate(`/classifications?id=${row.entity_id}`);
    else if (row.entity_type === "glossary_term") navigate(`/glossary?term_id=${row.entity_id}`);
    else if (row.entity_type === "process") navigate("/lineage");
    else navigate("/catalog");
  };

  const favoriteColumns = [
    {
      title: "资产",
      key: "name",
      render: (_: unknown, row: FavoriteRead) => (
        <div>
          <span className="catalog-table-name" onClick={() => openFavorite(row)}>
            {row.entity_name}
          </span>
          <div className="catalog-table-sub">{row.subtitle}</div>
        </div>
      ),
    },
    {
      title: "类型",
      dataIndex: "entity_type",
      key: "entity_type",
      width: 120,
      render: (val: string) => <Tag color="blue">{ENTITY_TYPE_LABELS[val] || val}</Tag>,
    },
    {
      title: "备注",
      dataIndex: "note",
      key: "note",
      render: (val?: string | null) => val || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "收藏时间",
      dataIndex: "created_at",
      key: "created_at",
      width: 150,
      render: (val: string) => formatDateTime(val),
    },
    {
      title: "操作",
      key: "actions",
      width: 90,
      render: (_: unknown, row: FavoriteRead) => (
        <Button
          type="text"
          size="small"
          danger
          icon={<DeleteOutlined />}
          onClick={() => {
            Modal.confirm({
              title: `移除收藏「${row.entity_name}」？`,
              okType: "danger",
              autoFocusButton: "cancel",
              onOk: async () => {
                try {
                  await removeFavorite(row.id);
                  msg.success("已移除收藏");
                  void loadAll();
                } catch (err) {
                  msg.error(getErrorMessage(err));
                }
              },
            });
          }}
        />
      ),
    },
  ];

  const savedColumns = [
    {
      title: "搜索名称",
      dataIndex: "name",
      key: "name",
      render: (val: string, row: SavedSearchRead) => (
        <span className="catalog-table-name" onClick={() => navigate(buildSearchPath(row))}>
          {val}
        </span>
      ),
    },
    {
      title: "关键词",
      dataIndex: "keyword",
      key: "keyword",
      render: (val?: string | null) => val || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "筛选条件",
      key: "filters",
      render: (_: unknown, row: SavedSearchRead) => {
        const entries = Object.entries(row.filters_json || {}).filter(
          ([, v]) => v !== undefined && v !== null && `${v}` !== "",
        );
        if (entries.length === 0) return <span className="ui-muted">{EMPTY_TEXT}</span>;
        return (
          <div className="ui-tag-flow">
            {entries.map(([k, v]) => (
              <Tag key={k}>
                {k}: {String(v)}
              </Tag>
            ))}
          </div>
        );
      },
    },
    {
      title: "保存时间",
      dataIndex: "updated_at",
      key: "updated_at",
      width: 150,
      render: (val: string) => formatDateTime(val),
    },
    {
      title: "操作",
      key: "actions",
      width: 150,
      render: (_: unknown, row: SavedSearchRead) => (
        <>
          <Button
            type="link"
            size="small"
            icon={<SearchOutlined />}
            onClick={() => navigate(buildSearchPath(row))}
          >
            应用
          </Button>
          <Button
            type="text"
            size="small"
            danger
            icon={<DeleteOutlined />}
            onClick={() => {
              Modal.confirm({
                title: `删除保存搜索「${row.name}」？`,
                okType: "danger",
                autoFocusButton: "cancel",
                onOk: async () => {
                  try {
                    await deleteSavedSearch(row.id);
                    msg.success("已删除保存搜索");
                    void loadAll();
                  } catch (err) {
                    msg.error(getErrorMessage(err));
                  }
                },
              });
            }}
          />
        </>
      ),
    },
  ];

  return (
    <div className="page-shell">
      <PageHeader
        title="收藏与保存搜索 (Favorites)"
        subtitle="管理个人收藏的资产与常用多维搜索条件"
        extra={
          <Button icon={<SearchOutlined />} onClick={() => navigate("/search")}>
            前往全局搜索
          </Button>
        }
      />

      <div className="ui-card">
        <Tabs defaultActiveKey="favorites">
          <Tabs.TabPane
            tab={
              <span>
                <StarFilled /> 我的收藏 ({favorites.length})
              </span>
            }
            key="favorites"
          >
            {favorites.length === 0 && !loading ? (
              <PageEmpty
                title="暂无收藏资产"
                description="在资产目录或表详情页点击星标即可加入收藏"
              />
            ) : (
              <Table
                rowKey="id"
                loading={loading}
                columns={favoriteColumns}
                dataSource={favorites}
                pagination={false}
                scroll={{ x: "max-content" }}
              />
            )}
          </Tabs.TabPane>

          <Tabs.TabPane tab={`保存的搜索 (${savedSearches.length})`} key="searches">
            {savedSearches.length === 0 && !loading ? (
              <PageEmpty
                title="暂无保存的搜索"
                description="在全局搜索页设置筛选条件后点击「保存当前搜索」"
              />
            ) : (
              <Table
                rowKey="id"
                loading={loading}
                columns={savedColumns}
                dataSource={savedSearches}
                pagination={false}
                scroll={{ x: "max-content" }}
              />
            )}
          </Tabs.TabPane>
        </Tabs>
      </div>
    </div>
  );
}
