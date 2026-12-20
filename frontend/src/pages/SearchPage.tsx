import { useCallback, useEffect, useState } from "react";
import { Button, Input, Modal, Pagination } from "antd";
import { SaveOutlined, SearchOutlined } from "@ant-design/icons";
import { useNavigate, useSearchParams } from "react-router-dom";
import { searchAssets } from "../api/search";
import { SearchResponse, SearchResultItem } from "../api/types";
import { createSavedSearch } from "../api/workspace";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { DATA_SOURCE_LABELS, ENTITY_TYPE_LABELS } from "../utils/metaOptions";

export function SearchPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const msg = useMessageApi();

  const [keyword, setKeyword] = useState(searchParams.get("keyword") || "");
  const [entityType, setEntityType] = useState(searchParams.get("entity_type") || "");
  const [sourceType, setSourceType] = useState(searchParams.get("source_type") || "");
  const [clsId, setClsId] = useState(searchParams.get("classification_id") || "");
  const [owner, setOwner] = useState(searchParams.get("owner") || "");
  const [page, setPage] = useState(1);

  const [data, setData] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const [saveModal, setSaveModal] = useState(false);
  const [saveName, setSaveName] = useState("");

  const runSearch = useCallback(
    async (targetPage = page) => {
      setLoading(true);
      try {
        const res = await searchAssets({
          keyword: keyword.trim() || undefined,
          entity_type: entityType || undefined,
          source_type: sourceType || undefined,
          classification_id: clsId ? Number(clsId) : undefined,
          owner: owner || undefined,
          page: targetPage,
          page_size: 12,
        });
        setData(res);
      } catch (err) {
        msg.error(getErrorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [keyword, entityType, sourceType, clsId, owner, page, msg],
  );

  useEffect(() => {
    void runSearch(page);
  }, [runSearch, page]);

  // 地址栏查询变化（例如从收藏页/保存搜索跳转）时同步到筛选状态
  useEffect(() => {
    const nextKeyword = searchParams.get("keyword") || "";
    const nextEntityType = searchParams.get("entity_type") || "";
    const nextSourceType = searchParams.get("source_type") || "";
    const nextClsId = searchParams.get("classification_id") || "";
    const nextOwner = searchParams.get("owner") || "";
    setKeyword((prev) => (prev === nextKeyword ? prev : nextKeyword));
    setEntityType((prev) => (prev === nextEntityType ? prev : nextEntityType));
    setSourceType((prev) => (prev === nextSourceType ? prev : nextSourceType));
    setClsId((prev) => (prev === nextClsId ? prev : nextClsId));
    setOwner((prev) => (prev === nextOwner ? prev : nextOwner));
    setPage(1);
  }, [searchParams]);

  const syncQuery = () => {
    const next: Record<string, string> = {};
    if (keyword.trim()) next.keyword = keyword.trim();
    if (entityType) next.entity_type = entityType;
    if (sourceType) next.source_type = sourceType;
    if (clsId) next.classification_id = clsId;
    if (owner) next.owner = owner;
    setSearchParams(next);
  };

  const handleOpen = (item: SearchResultItem) => {
    if (item.entity_type === "table") navigate(`/tables/${item.entity_id}`);
    else if (item.entity_type === "column" && item.table_id) navigate(`/tables/${item.table_id}`);
    else if (item.entity_type === "classification")
      navigate(`/classifications?id=${item.entity_id}`);
    else if (item.entity_type === "glossary_term") navigate(`/glossary?term_id=${item.entity_id}`);
    else navigate("/lineage");
  };

  const facets = data?.facets || {};

  return (
    <div className="page-shell">
      <PageHeader
        title="全局搜索"
        subtitle="跨表、字段、标签、业务术语与血缘任务的组合分面检索"
        extra={
          <Button icon={<SaveOutlined />} onClick={() => setSaveModal(true)}>
            保存当前搜索
          </Button>
        }
      />

      <div className="ui-card search-hero-card">
        <Input
          size="large"
          prefix={<SearchOutlined className="ui-muted" />}
          placeholder="输入表名、字段名、注释、标签、术语或负责人..."
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onPressEnter={() => {
            setPage(1);
            syncQuery();
          }}
          allowClear
        />
        <Button
          type="primary"
          size="large"
          icon={<SearchOutlined />}
          loading={loading}
          onClick={() => {
            setPage(1);
            syncQuery();
          }}
        >
          搜索
        </Button>
      </div>

      <div className="search-layout">
        <div className="ui-card">
          <div className="search-facet-group">
            <div className="search-facet-title">资产类型</div>
            <div
              className={`search-facet-option ${!entityType ? "search-facet-option-active" : ""}`}
              onClick={() => {
                setEntityType("");
                setPage(1);
              }}
            >
              <span>全部</span>
              <span className="search-facet-count">{data?.total ?? 0}</span>
            </div>
            {(facets.entity_type || []).map((b) => (
              <div
                key={b.value}
                className={`search-facet-option ${entityType === b.value ? "search-facet-option-active" : ""}`}
                onClick={() => {
                  setEntityType(entityType === b.value ? "" : b.value);
                  setPage(1);
                }}
              >
                <span>{ENTITY_TYPE_LABELS[b.value] || b.label}</span>
                <span className="search-facet-count">{b.count}</span>
              </div>
            ))}
          </div>

          <div className="search-facet-group">
            <div className="search-facet-title">数据源类型</div>
            {(facets.source_type || []).map((b) => (
              <div
                key={b.value}
                className={`search-facet-option ${sourceType === b.value ? "search-facet-option-active" : ""}`}
                onClick={() => {
                  setSourceType(sourceType === b.value ? "" : b.value);
                  setPage(1);
                }}
              >
                <span>{DATA_SOURCE_LABELS[b.value] || b.label}</span>
                <span className="search-facet-count">{b.count}</span>
              </div>
            ))}
          </div>

          <div className="search-facet-group">
            <div className="search-facet-title">分类标签</div>
            {(facets.classification_id || []).map((b) => (
              <div
                key={b.value}
                className={`search-facet-option ${clsId === b.value ? "search-facet-option-active" : ""}`}
                onClick={() => {
                  setClsId(clsId === b.value ? "" : b.value);
                  setPage(1);
                }}
              >
                <span>{b.label}</span>
                <span className="search-facet-count">{b.count}</span>
              </div>
            ))}
          </div>

          <div className="search-facet-group">
            <div className="search-facet-title">负责人</div>
            {(facets.owner || []).map((b) => (
              <div
                key={b.value}
                className={`search-facet-option ${owner === b.value ? "search-facet-option-active" : ""}`}
                onClick={() => {
                  setOwner(owner === b.value ? "" : b.value);
                  setPage(1);
                }}
              >
                <span>{b.label}</span>
                <span className="search-facet-count">{b.count}</span>
              </div>
            ))}
          </div>
        </div>

        <div>
          {(data?.items || []).length === 0 ? (
            <div className="ui-card">
              <PageEmpty title="没有匹配的结果" description="尝试缩短关键词或放宽左侧筛选条件" />
            </div>
          ) : (
            <>
              {(data?.items || []).map((item) => (
                <div
                  key={`${item.entity_type}:${item.entity_id}`}
                  className="search-result-card"
                  onClick={() => handleOpen(item)}
                >
                  <div className="search-result-head">
                    <div>
                      <div className="search-result-title-row">
                        <span className="search-result-title">{item.title}</span>
                        {item.display_name ? (
                          <span className="search-result-cn">{item.display_name}</span>
                        ) : null}
                      </div>
                      <div className="search-result-sub">
                        {item.subtitle}
                        {item.owner ? ` · 负责人：${item.owner}` : ""}
                      </div>
                    </div>
                    <span className="atlas-tag-badge atlas-tag-badge-slate">
                      {ENTITY_TYPE_LABELS[item.entity_type] || item.entity_type}
                    </span>
                  </div>
                  {item.description ? (
                    <div className="search-result-desc" title={item.description}>
                      {item.description}
                    </div>
                  ) : null}
                  {item.tags.length > 0 ? (
                    <div style={{ marginTop: 8 }} className="ui-tag-flow">
                      {item.tags.map((tg, idx) => (
                        <TagBadge
                          key={`${tg.name}-${tg.source}-${idx}`}
                          name={tg.name}
                          color={tg.color}
                          source={tg.source}
                        />
                      ))}
                    </div>
                  ) : null}
                </div>
              ))}
              <div style={{ textAlign: "right", marginTop: 12 }}>
                <Pagination
                  current={page}
                  pageSize={12}
                  total={data?.total || 0}
                  showTotal={(t) => `共 ${t} 条结果`}
                  onChange={(p) => setPage(p)}
                />
              </div>
            </>
          )}
        </div>
      </div>

      <Modal
        title="保存当前搜索条件"
        visible={saveModal}
        onCancel={() => setSaveModal(false)}
        onOk={async () => {
          if (!saveName.trim()) {
            msg.warning("请输入搜索名称");
            return;
          }
          try {
            const filters_json: Record<string, string> = {};
            if (entityType) filters_json.entity_type = entityType;
            if (sourceType) filters_json.source_type = sourceType;
            if (clsId) filters_json.classification_id = clsId;
            if (owner) filters_json.owner = owner;
            await createSavedSearch({
              name: saveName.trim(),
              keyword: keyword.trim() || undefined,
              filters_json,
            });
            msg.success("已保存到个人常用搜索");
            setSaveName("");
            setSaveModal(false);
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Input
          placeholder="例如：核心交易域 PII 表"
          value={saveName}
          onChange={(e) => setSaveName(e.target.value)}
        />
      </Modal>
    </div>
  );
}
