import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Form, Input, Pagination, Spin } from "antd";
import { SaveOutlined, SearchOutlined } from "@ant-design/icons";
import { useNavigate, useSearchParams } from "react-router-dom";
import { searchAssets } from "../api/search";
import { SearchResponse, SearchResultItem } from "../api/types";
import { createSavedSearch } from "../api/workspace";
import { EntityModal } from "../components/EntityModal";
import { SearchScopeChips } from "../components/SearchScopeChips";
import { PageLoading } from "../components/Loading";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { buildEntityPath } from "../utils/entityLinks";
import { getErrorMessage } from "../utils/error";
import { SPIN_SIZE } from "../utils/loading";
import { DATA_SOURCE_LABELS, ENTITY_TYPE_LABELS } from "../utils/metaOptions";
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from "../utils/pagination";
import { getSearchScope, parseSearchInput } from "../utils/searchScope";

const SEARCH_DEBOUNCE_MS = 300;

export function SearchPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const msg = useMessageApi();

  const [inputValue, setInputValue] = useState(searchParams.get("keyword") || "");
  // 已提交给查询的输入快照：输入框防抖 300ms 后才同步，避免每敲一个字符就发一次搜索请求
  const [appliedInput, setAppliedInput] = useState(inputValue);
  const [entityType, setEntityType] = useState(searchParams.get("entity_type") || "");
  const [sourceType, setSourceType] = useState(searchParams.get("source_type") || "");
  const [clsId, setClsId] = useState(searchParams.get("classification_id") || "");
  const [owner, setOwner] = useState(searchParams.get("owner") || "");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [data, setData] = useState<SearchResponse | null>(null);
  // 进入页面即会发起首次查询，初始置 true 避免先闪一下「没有匹配的结果」
  const [loading, setLoading] = useState(true);

  // Alfred 风格类型前缀（如「表 订单」「table:订单」）实时生效：前缀优先于左侧/芯片的类型选择
  const parsed = parseSearchInput(inputValue);
  const effectiveEntityType = parsed.triggered ? parsed.entityType : entityType;
  const effectiveKeyword = parsed.triggered ? parsed.keyword : inputValue.trim();
  const activeScope = parsed.triggered ? getSearchScope(parsed.entityType) : undefined;

  const [saveModal, setSaveModal] = useState(false);
  const [saveForm] = Form.useForm();

  // 输入防抖：停止输入 300ms 后才真正发起查询；回车/点击搜索/切换类型芯片走 flush 立即生效
  useEffect(() => {
    if (inputValue === appliedInput) return;
    const timer = window.setTimeout(() => setAppliedInput(inputValue), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [inputValue, appliedInput]);

  // 真正参与查询的生效值取自已提交的输入快照（页面提示仍用 inputValue 即时反馈）
  const appliedParsed = parseSearchInput(appliedInput);
  const appliedKeyword = appliedParsed.triggered ? appliedParsed.keyword : appliedInput.trim();
  const appliedEntityType = appliedParsed.triggered ? appliedParsed.entityType : entityType;

  // 请求序号：慢请求晚于新请求返回时直接丢弃，避免旧结果覆盖新结果
  const searchSeqRef = useRef(0);
  // 进行中的请求标识（参数快照）：同一查询已在途时复用，避免严格模式下重复发同一请求
  const inflightSearchKeyRef = useRef<string | null>(null);

  const runSearch = useCallback(
    async (targetPage: number) => {
      const params = {
        keyword: appliedKeyword || undefined,
        entity_type: appliedEntityType || undefined,
        source_type: sourceType || undefined,
        classification_id: clsId ? Number(clsId) : undefined,
        owner: owner || undefined,
        page: targetPage,
        page_size: pageSize,
      };
      const key = JSON.stringify(params);
      if (inflightSearchKeyRef.current === key) return;
      const seq = searchSeqRef.current + 1;
      searchSeqRef.current = seq;
      inflightSearchKeyRef.current = key;
      setLoading(true);
      try {
        const res = await searchAssets(params);
        if (seq !== searchSeqRef.current) return;
        setData(res);
      } catch (err) {
        if (seq === searchSeqRef.current) {
          msg.error(getErrorMessage(err));
        }
      } finally {
        if (seq === searchSeqRef.current) {
          inflightSearchKeyRef.current = null;
          setLoading(false);
        }
      }
    },
    [appliedKeyword, appliedEntityType, sourceType, clsId, owner, pageSize, msg],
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
    setInputValue((prev) => (prev === nextKeyword ? prev : nextKeyword));
    setAppliedInput((prev) => (prev === nextKeyword ? prev : nextKeyword));
    setEntityType((prev) => (prev === nextEntityType ? prev : nextEntityType));
    setSourceType((prev) => (prev === nextSourceType ? prev : nextSourceType));
    setClsId((prev) => (prev === nextClsId ? prev : nextClsId));
    setOwner((prev) => (prev === nextOwner ? prev : nextOwner));
    setPage(1);
  }, [searchParams]);

  const syncQuery = (nextKeyword: string, nextType: string) => {
    const next: Record<string, string> = {};
    if (nextKeyword) next.keyword = nextKeyword;
    if (nextType) next.entity_type = nextType;
    if (sourceType) next.source_type = sourceType;
    if (clsId) next.classification_id = clsId;
    if (owner) next.owner = owner;
    setSearchParams(next);
  };

  const handleSubmit = () => {
    // 提交时把类型前缀落回筛选状态，输入框只保留查询词，便于继续调整左侧筛选
    if (parsed.triggered) {
      setInputValue(parsed.keyword);
      setEntityType(parsed.entityType);
    }
    // 回车 / 点击搜索立即生效，不等防抖
    setAppliedInput(parsed.triggered ? parsed.keyword : inputValue);
    setPage(1);
    syncQuery(effectiveKeyword, effectiveEntityType);
  };

  const changeEntityType = (next: string) => {
    if (parsed.triggered) {
      setInputValue(parsed.keyword);
    }
    setAppliedInput(parsed.triggered ? parsed.keyword : inputValue);
    setEntityType(next);
    setPage(1);
  };

  const handleOpen = (item: SearchResultItem) => {
    navigate(buildEntityPath(item.entity_type, item.entity_id, item.table_id));
  };

  const facets = data?.facets || {};

  return (
    <div className="page-shell">
      <PageHeader
        title="全局搜索"
        extra={
          <Button icon={<SaveOutlined />} onClick={() => setSaveModal(true)}>
            保存当前搜索
          </Button>
        }
      />

      <div className="ui-card search-hero-card">
        <div className="search-hero-row">
          <Input
            size="large"
            prefix={<SearchOutlined className="ui-muted" />}
            placeholder="输入关键词搜索，或输入「表 订单」「字段 手机号」限定类型..."
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onPressEnter={handleSubmit}
            allowClear
          />
          <Button
            type="primary"
            size="large"
            icon={<SearchOutlined />}
            loading={loading}
            onClick={handleSubmit}
          >
            搜索
          </Button>
        </div>
        <div className="search-hero-scope">
          <SearchScopeChips activeType={effectiveEntityType} onSelect={changeEntityType} />
          <div className="search-scope-hint">
            {parsed.triggered && activeScope
              ? `已限定「${activeScope.label}」，仅展示${activeScope.label}结果（前缀 ${inputValue.trim().split(/[\s:：]/)[0]}）`
              : "类型前缀：输入「表 订单」「table:订单」「字段 手机号」「术语 活跃用户」可只搜索指定类型"}
          </div>
        </div>
      </div>

      <div className="search-layout">
        <div className="ui-card">
          <div className="search-facet-group">
            <div className="search-facet-title">资产类型</div>
            <div
              className={`search-facet-option ${!effectiveEntityType ? "search-facet-option-active" : ""}`}
              onClick={() => changeEntityType("")}
            >
              <span>全部</span>
              <span className="search-facet-count">{data?.total ?? 0}</span>
            </div>
            {(facets.entity_type || []).map((b) => (
              <div
                key={b.value}
                className={`search-facet-option ${effectiveEntityType === b.value ? "search-facet-option-active" : ""}`}
                onClick={() => changeEntityType(effectiveEntityType === b.value ? "" : b.value)}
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
          {loading && !data ? (
            <PageLoading />
          ) : (
            <Spin size={SPIN_SIZE} spinning={loading} tip="加载中...">
              {(data?.items || []).length === 0 ? (
                <div className="ui-card">
                  <PageEmpty
                    title="没有匹配的结果"
                    description="尝试缩短关键词或放宽左侧筛选条件"
                  />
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
                            {item.entity_type !== "table" && item.table_display_name
                              ? ` · ${item.table_display_name}`
                              : ""}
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
                      pageSize={pageSize}
                      total={data?.total || 0}
                      showTotal={(t) => `共 ${t} 条结果`}
                      showSizeChanger
                      pageSizeOptions={PAGE_SIZE_OPTIONS}
                      onChange={(p, size) => {
                        setPage(p);
                        setPageSize(size);
                      }}
                    />
                  </div>
                </>
              )}
            </Spin>
          )}
        </div>
      </div>

      <EntityModal
        open={saveModal}
        title="保存当前搜索条件"
        icon={<SaveOutlined />}
        tone="success"
        form={saveForm}
        okText="保存搜索"
        onCancel={() => setSaveModal(false)}
        onFinish={async (vals) => {
          const filters_json: Record<string, string> = {};
          if (effectiveEntityType) filters_json.entity_type = effectiveEntityType;
          if (sourceType) filters_json.source_type = sourceType;
          if (clsId) filters_json.classification_id = clsId;
          if (owner) filters_json.owner = owner;
          try {
            await createSavedSearch({
              name: String(vals.name).trim(),
              keyword: effectiveKeyword || undefined,
              filters_json,
            });
            msg.success("已保存到个人常用搜索");
            setSaveModal(false);
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="name"
          label="搜索方案名称"
          className="form-span-full"
          rules={[{ required: true, whitespace: true, message: "请输入搜索方案名称" }]}
        >
          <Input placeholder="例如：核心交易域 PII 表" maxLength={128} allowClear />
        </Form.Item>
      </EntityModal>
    </div>
  );
}
