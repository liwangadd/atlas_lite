import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Form, Input, Modal, Select, Space, Table, Tag } from "antd";
import { DeleteOutlined, EditOutlined, PlusOutlined, TagsOutlined } from "@ant-design/icons";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  createClassification,
  deleteClassification,
  fetchClassificationAssets,
  fetchClassifications,
  updateClassification,
} from "../api/classification";
import { ClassificationRead, PaginationPage, TaggedAssetItem } from "../api/types";
import { useAccess } from "../app/accessContextValue";
import { EntityModal } from "../components/EntityModal";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { TAG_COLOR_OPTIONS } from "../utils/metaOptions";
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from "../utils/pagination";

export function ClassificationPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { canEdit } = useAccess();
  const msg = useMessageApi();

  const [list, setList] = useState<ClassificationRead[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(
    params.get("id") ? Number(params.get("id")) : null,
  );
  const [assetPage, setAssetPage] = useState<PaginationPage<TaggedAssetItem> | null>(null);
  // 选中标签即会拉取资产，初始置 true 避免表格先闪一帧空数据
  const [assetLoading, setAssetLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const assetsSeqRef = useRef(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ClassificationRead | null>(null);
  const [form] = Form.useForm();

  const loadList = useCallback(async () => {
    try {
      const rows = await fetchClassifications();
      setList(rows);
      if (!selectedId && rows.length > 0) {
        setSelectedId(rows[0].id);
      }
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  }, [msg, selectedId]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (!selectedId) {
      setAssetPage(null);
      return;
    }
    const seq = assetsSeqRef.current + 1;
    assetsSeqRef.current = seq;
    setAssetLoading(true);
    fetchClassificationAssets(selectedId, { page, page_size: pageSize })
      .then((res) => {
        if (seq === assetsSeqRef.current) setAssetPage(res);
      })
      .catch((err) => {
        if (seq === assetsSeqRef.current) msg.error(getErrorMessage(err));
      })
      .finally(() => {
        if (seq === assetsSeqRef.current) setAssetLoading(false);
      });
  }, [selectedId, page, pageSize, msg]);

  const current = list.find((c) => c.id === selectedId) || null;

  const columns = [
    {
      title: "资产",
      key: "entity",
      render: (_: unknown, row: TaggedAssetItem) => (
        <span className="catalog-table-name" onClick={() => navigate(`/tables/${row.table_id}`)}>
          {row.entity_type === "column" ? `${row.table_name}.${row.entity_name}` : row.table_name}
        </span>
      ),
    },
    {
      title: "类型",
      dataIndex: "entity_type",
      key: "entity_type",
      width: 90,
      render: (v: string) => <Tag>{v === "column" ? "字段" : "数据表"}</Tag>,
    },
    {
      title: "位置",
      key: "loc",
      render: (_: unknown, row: TaggedAssetItem) =>
        `${row.data_source_name} / ${row.database_name}`,
    },
    {
      title: "传播设置",
      key: "prop",
      width: 180,
      render: (_: unknown, row: TaggedAssetItem) => (
        <Space size={4}>
          <Tag color={row.propagate_to_lineage ? "blue" : "default"}>
            血缘:{row.propagate_to_lineage ? "开" : "关"}
          </Tag>
          <Tag color={row.propagate_to_columns ? "cyan" : "default"}>
            字段:{row.propagate_to_columns ? "开" : "关"}
          </Tag>
        </Space>
      ),
    },
  ];

  return (
    <div className="page-shell">
      <PageHeader
        title="分类标签 (Classifications)"
        extra={
          canEdit ? (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                setEditing(null);
                form.resetFields();
                form.setFieldsValue({ color: "blue" });
                setModalOpen(true);
              }}
            >
              新建标签
            </Button>
          ) : null
        }
      />

      <div className="split-panel-layout">
        <div className="ui-card">
          <div className="ui-card-header">
            <h2 className="ui-card-title">标签清单 ({list.length})</h2>
          </div>
          <div className="split-list-body">
            {list.map((cls) => (
              <div
                key={cls.id}
                className={`split-list-item ${cls.id === selectedId ? "split-list-item-active" : ""}`}
                onClick={() => {
                  setSelectedId(cls.id);
                  setPage(1);
                  setAssetPage(null);
                }}
              >
                <span style={{ paddingLeft: cls.parent_id ? 16 : 0 }}>
                  <TagBadge name={cls.name} color={cls.color} />
                </span>
                <span className="ui-muted" style={{ fontSize: 12 }}>
                  {cls.attached_count}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="ui-card">
          {!current ? (
            <PageEmpty title="请选择左侧分类标签" />
          ) : (
            <>
              <div className="ui-card-header">
                <Space size={8}>
                  <TagBadge name={current.name} color={current.color} />
                  <span className="ui-muted" style={{ fontSize: 13 }}>
                    {current.description || "暂无说明"}
                  </span>
                </Space>
                {canEdit ? (
                  <Space size={6}>
                    <Button
                      size="small"
                      icon={<EditOutlined />}
                      onClick={() => {
                        setEditing(current);
                        form.setFieldsValue(current);
                        setModalOpen(true);
                      }}
                    >
                      编辑
                    </Button>
                    <Button
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      onClick={() => {
                        Modal.confirm({
                          title: `确定删除标签「${current.name}」？`,
                          okType: "danger",
                          autoFocusButton: "cancel",
                          onOk: async () => {
                            try {
                              await deleteClassification(current.id);
                              msg.success("已删除标签");
                              setSelectedId(null);
                              setPage(1);
                              setAssetPage(null);
                              void loadList();
                            } catch (err) {
                              msg.error(getErrorMessage(err));
                            }
                          },
                        });
                      }}
                    >
                      删除
                    </Button>
                  </Space>
                ) : null}
              </div>

              <div className="ui-card-pad">
                <div className="ui-section-label" style={{ marginBottom: 10 }}>
                  直接挂载资产 ({assetPage?.total || 0})
                </div>
                <Table
                  rowKey={(r) => `${r.entity_type}:${r.entity_id}`}
                  loading={assetLoading}
                  columns={columns}
                  dataSource={assetPage?.items || []}
                  pagination={{
                    current: page,
                    pageSize,
                    total: assetPage?.total || 0,
                    showSizeChanger: true,
                    pageSizeOptions: PAGE_SIZE_OPTIONS,
                    showTotal: (t) => `共 ${t} 项`,
                    onChange: (p, size) => {
                      setPage(p);
                      setPageSize(size);
                    },
                  }}
                  scroll={{ x: "max-content" }}
                />
              </div>
            </>
          )}
        </div>
      </div>

      <EntityModal
        open={modalOpen}
        title={editing ? "编辑分类标签" : "新建分类标签"}
        icon={editing ? <EditOutlined /> : <TagsOutlined />}
        tone={editing ? "brand" : "purple"}
        form={form}
        okText={editing ? "保存修改" : "创建标签"}
        onCancel={() => setModalOpen(false)}
        onFinish={async (vals) => {
          try {
            if (editing) {
              await updateClassification(editing.id, { ...vals, version: editing.version });
              msg.success("已更新标签");
            } else {
              const created = await createClassification(vals);
              msg.success("已创建标签");
              setSelectedId(created.id);
            }
            setModalOpen(false);
            void loadList();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="name"
          label="标签名称"
          rules={[{ required: true, whitespace: true, message: "请输入标签名称" }]}
        >
          <Input placeholder="例如 PII敏感" maxLength={64} allowClear />
        </Form.Item>
        <Form.Item name="color" label="色位" rules={[{ required: true, message: "请选择色位" }]}>
          <Select options={TAG_COLOR_OPTIONS} />
        </Form.Item>
        <Form.Item name="parent_id" label="父分类">
          <Select
            allowClear
            placeholder="不选则为顶级分类"
            options={list
              .filter((c) => !editing || c.id !== editing.id)
              .map((c) => ({ value: c.id, label: c.name }))}
          />
        </Form.Item>
        <Form.Item name="description" label="说明" className="form-span-full">
          <Input.TextArea rows={3} maxLength={512} showCount />
        </Form.Item>
      </EntityModal>
    </div>
  );
}
