import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Form, Input, Modal, Select, Space, Table, Tag, Tooltip, Tree } from "antd";
import type { DataNode } from "antd/lib/tree";
import {
  CloudUploadOutlined,
  DatabaseOutlined,
  FolderOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
  StarFilled,
  StarOutlined,
  TableOutlined,
} from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import {
  createDatabase,
  createDataSource,
  createTable,
  fetchCatalogTree,
  fetchDatabases,
  fetchDataSources,
  fetchTables,
} from "../api/catalog";
import { fetchClassifications } from "../api/classification";
import {
  CatalogTreeNode,
  ClassificationRead,
  DatabaseRead,
  DataSourceRead,
  TableListItem,
} from "../api/types";
import { toggleFavorite } from "../api/workspace";
import { useAuth } from "../app/authContextValue";
import { PageHeader } from "../components/PageHeader";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import { DATA_SOURCE_LABELS, TABLE_TYPE_LABELS, toLabelOptions } from "../utils/metaOptions";

export function CatalogPage() {
  const navigate = useNavigate();
  const { canEdit } = useAuth();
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
  const [loading, setLoading] = useState(false);

  const [dsModal, setDsModal] = useState(false);
  const [dbModal, setDbModal] = useState(false);
  const [tblModal, setTblModal] = useState(false);
  const [dsForm] = Form.useForm();
  const [dbForm] = Form.useForm();
  const [tblForm] = Form.useForm();

  const loadMeta = useCallback(async () => {
    try {
      const [tr, dss, dbs, clss] = await Promise.all([
        fetchCatalogTree(),
        fetchDataSources(),
        fetchDatabases(),
        fetchClassifications(),
      ]);
      setTreeRaw(tr);
      setDataSources(dss);
      setDatabases(dbs);
      setClassifications(clss);
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  }, [msg]);

  const loadTables = useCallback(
    async (targetPage = page) => {
      setLoading(true);
      try {
        const res = await fetchTables({
          page: targetPage,
          page_size: 15,
          data_source_id: selectedDsId,
          database_id: selectedDbId,
          table_type: tableType || undefined,
          classification_id: clsFilter || undefined,
          keyword: keyword.trim() || undefined,
        });
        setTables(res.items);
        setTotal(res.total);
      } catch (err) {
        msg.error(getErrorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [page, selectedDsId, selectedDbId, tableType, clsFilter, keyword, msg],
  );

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  useEffect(() => {
    void loadTables(page);
  }, [loadTables, page]);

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
      return {
        key: node.key,
        title: (
          <span className="catalog-tree-title-row">
            <span>{node.title}</span>
            {node.node_type === "table" && node.subtitle ? (
              <span className="catalog-tree-cn">{node.subtitle}</span>
            ) : null}
          </span>
        ),
        icon,
        children: node.children.map(mapNode),
      };
    };
    return treeRaw.map(mapNode);
  }, [treeRaw]);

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
      setSelectedDsId(undefined);
      setSelectedDbId(id);
    }
    setPage(1);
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

  const columns = [
    {
      title: "表名 / 中文名",
      dataIndex: "name",
      key: "name",
      width: 300,
      render: (_: unknown, row: TableListItem) => (
        <div>
          <div className="catalog-table-title-row">
            <span className="catalog-table-name" onClick={() => navigate(`/tables/${row.id}`)}>
              {row.name}
            </span>
            {row.display_name ? (
              <Tooltip title={row.display_name}>
                <span className="catalog-table-cn">{row.display_name}</span>
              </Tooltip>
            ) : null}
          </div>
          <div className="catalog-table-sub">
            {row.data_source_name} / {row.database_name}
          </div>
        </div>
      ),
    },
    {
      title: "类型",
      dataIndex: "table_type",
      key: "table_type",
      width: 100,
      render: (val: string) => <Tag>{TABLE_TYPE_LABELS[val] || val}</Tag>,
    },
    {
      title: "描述",
      dataIndex: "description",
      key: "description",
      render: (val?: string | null) => val || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "分类标签（含传播）",
      key: "tags",
      width: 240,
      render: (_: unknown, row: TableListItem) =>
        row.tags.length === 0 ? (
          <span className="ui-muted">{EMPTY_TEXT}</span>
        ) : (
          <div className="ui-tag-flow">
            {row.tags.slice(0, 3).map((tg) => (
              <TagBadge
                key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                name={tg.classification_name}
                color={tg.color}
                source={tg.source}
                path={tg.propagation_path}
              />
            ))}
            {row.tags.length > 3 ? (
              <span className="ui-muted" style={{ fontSize: 12 }}>
                +{row.tags.length - 3}
              </span>
            ) : null}
          </div>
        ),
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
      width: 72,
      render: (_: unknown, row: TableListItem) => (
        <Tooltip title={row.is_favorited ? "取消收藏" : "收藏"}>
          <Button
            type="text"
            size="small"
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
      ),
    },
  ];

  return (
    <div className="page-shell">
      <PageHeader
        title="资产目录"
        subtitle="按数据源、数据库与表层级浏览、筛选及维护元数据"
        extra={
          <>
            <Button icon={<CloudUploadOutlined />} onClick={() => navigate("/ingestion")}>
              DDL 导入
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

      <div className="catalog-layout">
        <div className="ui-card catalog-tree-panel">
          <div className="ui-card-header">
            <h2 className="ui-card-title">目录树</h2>
            <div className="catalog-tree-actions">
              <Button
                type="text"
                size="small"
                icon={<ReloadOutlined />}
                onClick={() => void loadMeta()}
              />
            </div>
          </div>
          <div className="catalog-tree-body">
            <Tree showIcon defaultExpandAll treeData={treeData} onSelect={handleTreeSelect} />
          </div>
        </div>

        <div className="ui-card">
          <div className="catalog-filter-bar">
            <Input
              className="catalog-filter-input"
              prefix={<SearchOutlined className="ui-muted" />}
              placeholder="按表名、展示名或描述筛选"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onPressEnter={() => {
                setPage(1);
                void loadTables(1);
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
            <Space size={6}>
              <Button
                onClick={() => {
                  setSelectedDsId(undefined);
                  setSelectedDbId(undefined);
                  setTableType(null);
                  setClsFilter(null);
                  setKeyword("");
                  setPage(1);
                }}
              >
                重置
              </Button>
            </Space>
          </div>

          <Table
            rowKey="id"
            loading={loading}
            columns={columns}
            dataSource={tables}
            scroll={{ x: "max-content" }}
            pagination={{
              current: page,
              pageSize: 15,
              total,
              showTotal: (t) => `共 ${t} 张表`,
              onChange: (p) => setPage(p),
            }}
          />
        </div>
      </div>

      {/* 新建数据源 */}
      <Modal
        title="新建数据源"
        visible={dsModal}
        onCancel={() => setDsModal(false)}
        onOk={() => void dsForm.submit()}
        destroyOnClose
      >
        <Form
          form={dsForm}
          layout="vertical"
          initialValues={{ source_type: "mysql" }}
          onFinish={async (vals) => {
            try {
              await createDataSource(vals);
              msg.success("数据源创建成功");
              setDsModal(false);
              dsForm.resetFields();
              void loadMeta();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="name" label="名称" rules={[{ required: true }]}>
            <Input placeholder="例如 prod_mysql_orders" />
          </Form.Item>
          <Form.Item name="source_type" label="类型" rules={[{ required: true }]}>
            <Select options={toLabelOptions(DATA_SOURCE_LABELS)} />
          </Form.Item>
          <Form.Item name="cluster_name" label="集群/环境">
            <Input placeholder="prod-hz-a" />
          </Form.Item>
          <Form.Item name="owner" label="负责人">
            <Input />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 新建数据库 */}
      <Modal
        title="新建数据库"
        visible={dbModal}
        onCancel={() => setDbModal(false)}
        onOk={() => void dbForm.submit()}
        destroyOnClose
      >
        <Form
          form={dbForm}
          layout="vertical"
          onFinish={async (vals) => {
            try {
              await createDatabase(vals);
              msg.success("数据库创建成功");
              setDbModal(false);
              dbForm.resetFields();
              void loadMeta();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="data_source_id" label="所属数据源" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="输入关键字搜索数据源"
              options={dataSources.map((d) => ({ value: d.id, label: d.name }))}
            />
          </Form.Item>
          <Form.Item name="name" label="数据库名" rules={[{ required: true }]}>
            <Input placeholder="例如 ods" />
          </Form.Item>
          <Form.Item name="display_name" label="中文展示名">
            <Input />
          </Form.Item>
          <Form.Item name="owner" label="负责人">
            <Input />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 新建表 */}
      <Modal
        title="新建数据表"
        visible={tblModal}
        onCancel={() => setTblModal(false)}
        onOk={() => void tblForm.submit()}
        destroyOnClose
      >
        <Form
          form={tblForm}
          layout="vertical"
          initialValues={{ table_type: "table" }}
          onFinish={async (vals) => {
            try {
              const created = await createTable({ ...vals, columns: [] });
              msg.success("表创建成功，正在进入详情页补充字段");
              setTblModal(false);
              tblForm.resetFields();
              navigate(`/tables/${created.id}`);
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="database_id" label="所属数据库" rules={[{ required: true }]}>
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
          <Form.Item name="name" label="表名" rules={[{ required: true }]}>
            <Input placeholder="例如 dwd_order_detail" />
          </Form.Item>
          <Form.Item name="display_name" label="中文展示名">
            <Input />
          </Form.Item>
          <Form.Item name="table_type" label="表类型" rules={[{ required: true }]}>
            <Select options={toLabelOptions(TABLE_TYPE_LABELS)} />
          </Form.Item>
          <Form.Item name="owner" label="负责人">
            <Input />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
