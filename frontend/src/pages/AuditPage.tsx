import { useCallback, useEffect, useState } from "react";
import { Button, Input, Pagination, Select, Table, Tag } from "antd";
import { ReloadOutlined, SearchOutlined } from "@ant-design/icons";
import { fetchAuditLogs } from "../api/audit";
import { AuditLogRead } from "../api/types";
import { AuditChangeList } from "../components/AuditChangeList";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import {
  AUDIT_ACTION_LABELS,
  ENTITY_TYPE_LABELS,
  actionTone,
  toLabelOptions,
} from "../utils/metaOptions";

const PAGE_SIZE = 20;

export function AuditPage() {
  const msg = useMessageApi();

  const [items, setItems] = useState<AuditLogRead[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);

  const [keyword, setKeyword] = useState("");
  const [entityType, setEntityType] = useState<string | null>(null);
  const [action, setAction] = useState<string | null>(null);
  const [actorName, setActorName] = useState("");
  const [applied, setApplied] = useState({
    keyword: "",
    entityType: "",
    action: "",
    actorName: "",
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchAuditLogs({
        page,
        page_size: PAGE_SIZE,
        keyword: applied.keyword.trim() || undefined,
        entity_type: applied.entityType || undefined,
        action: applied.action || undefined,
        actor_name: applied.actorName.trim() || undefined,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, applied, msg]);

  useEffect(() => {
    void load();
  }, [load]);

  const applyFilters = (nextPage = 1) => {
    setPage(nextPage);
    setApplied({
      keyword,
      entityType: entityType || "",
      action: action || "",
      actorName,
    });
  };

  const columns = [
    {
      title: "时间",
      dataIndex: "created_at",
      key: "created_at",
      width: 150,
      render: (val: string) => formatDateTime(val),
    },
    {
      title: "操作人",
      dataIndex: "actor_name",
      key: "actor_name",
      width: 110,
      render: (val: string) => `@${val || EMPTY_TEXT}`,
    },
    {
      title: "动作",
      dataIndex: "action",
      key: "action",
      width: 110,
      render: (val: string) => (
        <Tag className={`ui-tone-${actionTone(val)}`}>{AUDIT_ACTION_LABELS[val] || val}</Tag>
      ),
    },
    {
      title: "实体",
      key: "entity",
      width: 220,
      render: (_: unknown, row: AuditLogRead) => (
        <div>
          <div>
            {ENTITY_TYPE_LABELS[row.entity_type] || row.entity_type}
            {row.entity_id ? ` #${row.entity_id}` : ""}
          </div>
          {row.entity_label ? <div className="catalog-table-sub">{row.entity_label}</div> : null}
        </div>
      ),
    },
    {
      title: "变更摘要",
      dataIndex: "summary",
      key: "summary",
      render: (val?: string | null) => val || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "请求",
      key: "request",
      width: 190,
      render: (_: unknown, row: AuditLogRead) =>
        row.request_method ? (
          <span className="mono-text ui-muted">
            {row.request_method} {row.request_path || ""}
          </span>
        ) : (
          <span className="ui-muted">{EMPTY_TEXT}</span>
        ),
    },
  ];

  return (
    <div className="page-shell">
      <PageHeader
        title="变更审计 (Audit)"
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => void load()}>
            刷新
          </Button>
        }
      />

      <div className="ui-card">
        <div className="audit-filter-row">
          <Input
            className="audit-filter-input"
            prefix={<SearchOutlined className="ui-muted" />}
            placeholder="摘要 / 实体名称关键词"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            onPressEnter={() => applyFilters(1)}
            allowClear
          />
          <Select
            className="audit-filter-select"
            placeholder="实体类型"
            allowClear
            value={entityType}
            options={toLabelOptions(ENTITY_TYPE_LABELS)}
            onChange={(v) => setEntityType(v ?? null)}
          />
          <Select
            className="audit-filter-select"
            placeholder="动作类型"
            allowClear
            value={action}
            options={toLabelOptions(AUDIT_ACTION_LABELS)}
            onChange={(v) => setAction(v ?? null)}
          />
          <Input
            className="audit-filter-select"
            placeholder="操作人 username"
            value={actorName}
            onChange={(e) => setActorName(e.target.value)}
            onPressEnter={() => applyFilters(1)}
            allowClear
          />
          <Button type="primary" onClick={() => applyFilters(1)}>
            查询
          </Button>
          <Button
            onClick={() => {
              setKeyword("");
              setEntityType(null);
              setAction(null);
              setActorName("");
              setPage(1);
              setApplied({ keyword: "", entityType: "", action: "", actorName: "" });
            }}
          >
            重置
          </Button>
        </div>

        {items.length === 0 && !loading ? (
          <PageEmpty title="暂无审计记录" description="尝试放宽筛选条件" />
        ) : (
          <Table
            rowKey="id"
            loading={loading}
            columns={columns}
            dataSource={items}
            pagination={false}
            scroll={{ x: "max-content" }}
            expandable={{
              rowExpandable: (row) => !!(row.changes && row.changes.length > 0),
              expandedRowRender: (row) => <AuditChangeList changes={row.changes} />,
            }}
          />
        )}
      </div>

      <div className="audit-pagination-bar">
        <Pagination
          current={page}
          pageSize={PAGE_SIZE}
          total={total}
          showTotal={(t) => `共 ${t} 条审计记录`}
          onChange={(p) => setPage(p)}
        />
      </div>
    </div>
  );
}
