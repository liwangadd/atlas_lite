import { useCallback, useEffect, useState } from "react";
import { Button, Form, Input, Modal, Select, Switch, Table, Tabs, Tag, Tooltip } from "antd";
import {
  ArrowLeftOutlined,
  DeleteOutlined,
  EditOutlined,
  LinkOutlined,
  PlusOutlined,
  StarFilled,
  StarOutlined,
  StopOutlined,
  TagsOutlined,
  UndoOutlined,
} from "@ant-design/icons";
import { useNavigate, useParams } from "react-router-dom";
import { fetchAuditLogs } from "../api/audit";
import {
  createColumn,
  deleteColumn,
  deleteTable,
  fetchTableDetail,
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
import { fetchLineageGraph } from "../api/lineage";
import {
  AuditLogRead,
  ClassificationRead,
  ColumnRead,
  EffectiveTagRead,
  GlossaryTermRead,
  LineageGraphResponse,
  TableDetailRead,
} from "../api/types";
import { toggleFavorite } from "../api/workspace";
import { useAuth } from "../app/authContextValue";
import { AuditChangeList } from "../components/AuditChangeList";
import { ExpandableText } from "../components/ExpandableText";
import { LineageGraph } from "../components/LineageGraph";
import { PageLoading } from "../components/Loading";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import { AUDIT_ACTION_LABELS, TABLE_TYPE_LABELS } from "../utils/metaOptions";

export function TableDetailPage() {
  const { id } = useParams<{ id: string }>();
  const tableId = Number(id);
  const navigate = useNavigate();
  const { canEdit } = useAuth();
  const msg = useMessageApi();

  const [detail, setDetail] = useState<TableDetailRead | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState("schema");

  const [allTags, setAllTags] = useState<ClassificationRead[]>([]);
  const [allTerms, setAllTerms] = useState<GlossaryTermRead[]>([]);
  const [graph, setGraph] = useState<LineageGraphResponse>({ nodes: [], edges: [] });
  const [audits, setAudits] = useState<AuditLogRead[]>([]);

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

  const [tblForm] = Form.useForm();
  const [colForm] = Form.useForm();
  const [tagForm] = Form.useForm();
  const [termForm] = Form.useForm();
  const [blockForm] = Form.useForm();

  const loadDetail = useCallback(async () => {
    if (!tableId) return;
    setLoading(true);
    try {
      const data = await fetchTableDetail(tableId);
      setDetail(data);
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [tableId, msg]);

  const loadSideData = useCallback(async () => {
    if (!tableId) return;
    try {
      const [clsList, termList, g, au] = await Promise.all([
        fetchClassifications(),
        fetchGlossaryTerms(),
        fetchLineageGraph({ table_id: tableId, direction: "both", depth: 3 }),
        fetchAuditLogs({ entity_type: "table", entity_id: tableId, page_size: 30 }),
      ]);
      setAllTags(clsList);
      setAllTerms(termList);
      setGraph(g);
      setAudits(au.items);
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  }, [tableId, msg]);

  useEffect(() => {
    void loadDetail();
    void loadSideData();
  }, [loadDetail, loadSideData]);

  if (loading && !detail) return <PageLoading />;
  if (!detail) {
    return (
      <div className="page-shell">
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate("/catalog")}>
          返回目录
        </Button>
      </div>
    );
  }

  const handleToggleFav = async () => {
    try {
      const res = await toggleFavorite({ entity_type: "table", entity_id: detail.id });
      msg.success(res.favorited ? "已收藏该表" : "已取消收藏");
      void loadDetail();
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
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

  const colColumns = [
    {
      title: "#",
      dataIndex: "ordinal_position",
      key: "ordinal_position",
      width: 52,
    },
    {
      title: "字段名",
      dataIndex: "name",
      key: "name",
      width: 190,
      render: (name: string, row: ColumnRead) => (
        <div>
          <span className="mono-text" style={{ fontWeight: 600 }}>
            {name}
          </span>
          {row.is_primary_key ? (
            <Tag color="gold" style={{ marginLeft: 6, fontSize: 10 }}>
              PK
            </Tag>
          ) : null}
          {row.is_partition_key ? (
            <Tag color="purple" style={{ marginLeft: 6, fontSize: 10 }}>
              分区
            </Tag>
          ) : null}
        </div>
      ),
    },
    {
      title: "类型",
      dataIndex: "data_type",
      key: "data_type",
      width: 140,
      render: (v: string) => <span className="mono-text ui-muted">{v}</span>,
    },
    {
      title: "可空",
      dataIndex: "is_nullable",
      key: "is_nullable",
      width: 68,
      render: (v: boolean) => (v ? "是" : "否"),
    },
    {
      title: "中文名",
      dataIndex: "comment",
      key: "comment",
      width: 160,
      render: (v?: string | null) => v || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "字段说明",
      dataIndex: "description",
      key: "description",
      width: 260,
      render: (v?: string | null) => <ExpandableText text={v} />,
    },
    {
      title: "备注",
      dataIndex: "remark",
      key: "remark",
      width: 220,
      render: (v?: string | null) => <ExpandableText text={v} />,
    },
    {
      title: "标签（含继承）",
      key: "tags",
      width: 240,
      render: (_: unknown, row: ColumnRead) => (
        <div className="ui-tag-flow">
          {row.tags
            .filter((t) => !t.blocked)
            .map((tg) => (
              <TagBadge
                key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                name={tg.classification_name}
                color={tg.color}
                source={tg.source}
                path={tg.propagation_path}
                closable={canEdit && tg.source === "direct" && !!tg.attachment_id}
                onClose={() => {
                  if (!tg.attachment_id) return;
                  void detachTag(tg.attachment_id).then(() => {
                    msg.success("已移除字段标签");
                    void loadDetail();
                  });
                }}
              />
            ))}
          {canEdit ? (
            <Button
              type="dashed"
              size="small"
              icon={<PlusOutlined />}
              onClick={() => {
                setTagTarget({ type: "column", id: row.id, name: `${detail.name}.${row.name}` });
                tagForm.setFieldsValue({
                  propagate_to_lineage: false,
                  propagate_to_columns: false,
                });
                setTagModalOpen(true);
              }}
            />
          ) : null}
        </div>
      ),
    },
    ...(canEdit
      ? [
          {
            title: "操作",
            key: "actions",
            width: 96,
            render: (_: unknown, row: ColumnRead) => (
              <div>
                <Button
                  type="text"
                  size="small"
                  icon={<EditOutlined />}
                  onClick={() => {
                    setEditingCol(row);
                    colForm.setFieldsValue(row);
                    setColModalOpen(true);
                  }}
                />
                <Button
                  type="text"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  onClick={() => {
                    Modal.confirm({
                      title: `删除字段「${row.name}」？`,
                      okType: "danger",
                      autoFocusButton: "cancel",
                      onOk: async () => {
                        await deleteColumn(row.id);
                        msg.success("字段已删除");
                        void loadDetail();
                      },
                    });
                  }}
                />
              </div>
            ),
          },
        ]
      : []),
  ];

  const customAttrs = Object.entries(detail.custom_attributes || {});

  return (
    <div className="page-shell">
      <div className="td-header-card">
        <div className="td-breadcrumb">
          <Button
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate("/catalog")}
          >
            资产目录
          </Button>
          <span>/</span>
          <span>{detail.data_source_name}</span>
          <span>/</span>
          <span>{detail.database_name}</span>
        </div>

        <div className="td-title-row">
          <div className="td-title-left">
            <div className="page-header-title-row">
              <h1 className="td-title">{detail.name}</h1>
              {detail.display_name ? (
                <span className="td-title-cn">{detail.display_name}</span>
              ) : null}
              <Tag color="blue">{TABLE_TYPE_LABELS[detail.table_type] || detail.table_type}</Tag>
              {detail.storage_format ? <Tag>{detail.storage_format}</Tag> : null}
            </div>
            <div className="td-desc-row">
              {detail.description || (
                <span className="ui-muted">暂无表描述，点击「编辑表信息」补充</span>
              )}
            </div>
          </div>

          <div className="page-actions">
            <Tooltip title={detail.is_favorited ? "取消收藏" : "加入收藏"}>
              <Button
                icon={
                  detail.is_favorited ? (
                    <StarFilled style={{ color: "var(--ui-warning)" }} />
                  ) : (
                    <StarOutlined />
                  )
                }
                onClick={() => void handleToggleFav()}
              >
                {detail.is_favorited ? "已收藏" : "收藏"}
              </Button>
            </Tooltip>
            {canEdit ? (
              <>
                <Button
                  icon={<TagsOutlined />}
                  onClick={() => {
                    setTagTarget({ type: "table", id: detail.id, name: detail.name });
                    tagForm.setFieldsValue({
                      propagate_to_lineage: true,
                      propagate_to_columns: false,
                    });
                    setTagModalOpen(true);
                  }}
                >
                  打标签
                </Button>
                <Button
                  icon={<EditOutlined />}
                  onClick={() => {
                    tblForm.setFieldsValue({
                      display_name: detail.display_name,
                      table_type: detail.table_type,
                      owner: detail.owner,
                      storage_format: detail.storage_format,
                      description: detail.description,
                    });
                    setEditTableOpen(true);
                  }}
                >
                  编辑表信息
                </Button>
                <Button danger icon={<DeleteOutlined />} onClick={handleDeleteTable}>
                  删除
                </Button>
              </>
            ) : null}
          </div>
        </div>

        <div className="td-meta-strip">
          <span>负责人：{detail.owner || EMPTY_TEXT}</span>
          <span>
            血缘：上游 {detail.upstream_count} · 下游 {detail.downstream_count}
          </span>
          <span>版本：v{detail.version}</span>
          <span>更新：{formatDateTime(detail.updated_at)}</span>
        </div>

        {detail.tags.filter((t) => !t.blocked).length > 0 ? (
          <div style={{ marginTop: 12 }} className="ui-tag-flow">
            {detail.tags
              .filter((t) => !t.blocked)
              .map((tg) => (
                <TagBadge
                  key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                  name={tg.classification_name}
                  color={tg.color}
                  source={tg.source}
                  path={tg.propagation_path}
                />
              ))}
          </div>
        ) : null}
      </div>

      <div className="ui-card ui-card-pad">
        <Tabs activeKey={activeTab} onChange={setActiveTab}>
          <Tabs.TabPane tab="字段结构" key="schema">
            <div className="td-section-bar">
              <span className="ui-muted">展示字段定义、主外键与从表继承的分类标签</span>
              {canEdit ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<PlusOutlined />}
                  onClick={() => {
                    setEditingCol(null);
                    colForm.resetFields();
                    colForm.setFieldsValue({
                      is_nullable: true,
                      is_primary_key: false,
                      is_partition_key: false,
                    });
                    setColModalOpen(true);
                  }}
                >
                  新增字段
                </Button>
              ) : null}
            </div>
            <Table
              rowKey="id"
              columns={colColumns}
              dataSource={detail.columns}
              pagination={false}
              scroll={{ x: "max-content" }}
            />
          </Tabs.TabPane>

          <Tabs.TabPane tab="数据血缘" key="lineage">
            <div className="td-section-bar">
              <span className="ui-muted">当前表为中心展开上下游 3 层血缘；点击节点可跳转详情</span>
              <Button size="small" onClick={() => navigate(`/lineage?table_id=${detail.id}`)}>
                在血缘工作台打开
              </Button>
            </div>
            <LineageGraph
              graph={graph}
              height={440}
              onSelectNode={(n) => {
                if (n.node_type === "table" && n.entity_id !== detail.id) {
                  navigate(`/tables/${n.entity_id}`);
                }
              }}
            />
          </Tabs.TabPane>

          <Tabs.TabPane tab={`标签与传播 (${detail.tags.length})`} key="tags">
            <div className="td-section-bar">
              <span className="ui-muted">
                直接标签可开关「下游血缘传播 / 子字段传播」；传播标签支持单点屏蔽并阻断继续扩散
              </span>
              {canEdit ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<PlusOutlined />}
                  onClick={() => {
                    setTagTarget({ type: "table", id: detail.id, name: detail.name });
                    tagForm.setFieldsValue({
                      propagate_to_lineage: true,
                      propagate_to_columns: false,
                    });
                    setTagModalOpen(true);
                  }}
                >
                  挂载标签
                </Button>
              ) : null}
            </div>
            {detail.tags.length === 0 ? (
              <div className="ui-muted">暂无标签</div>
            ) : (
              detail.tags.map((tg) => (
                <div
                  className="td-prop-row"
                  key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                >
                  <div className="td-prop-info">
                    <TagBadge
                      name={tg.classification_name}
                      color={tg.color}
                      source={tg.source}
                      blocked={tg.blocked}
                      blockReason={tg.block_reason}
                      path={tg.propagation_path}
                    />
                    <div className="td-prop-path">
                      {tg.source === "direct"
                        ? "来源：当前表直接挂载"
                        : `传播路径：${tg.propagation_path.join(" → ")}`}
                      {tg.blocked && tg.block_reason ? ` · 屏蔽原因：${tg.block_reason}` : ""}
                    </div>
                  </div>

                  {canEdit ? (
                    <div className="td-prop-actions">
                      {tg.source === "direct" && tg.attachment_id ? (
                        <>
                          <Switch
                            size="small"
                            checkedChildren="血缘传播"
                            unCheckedChildren="血缘关闭"
                            checked={tg.propagate_to_lineage}
                            onChange={async (checked) => {
                              await updateTagAttachment(tg.attachment_id!, {
                                propagate_to_lineage: checked,
                              });
                              msg.success("已更新血缘传播开关");
                              void loadDetail();
                              void loadSideData();
                            }}
                          />
                          <Switch
                            size="small"
                            checkedChildren="字段传播"
                            unCheckedChildren="字段关闭"
                            checked={tg.propagate_to_columns}
                            onChange={async (checked) => {
                              await updateTagAttachment(tg.attachment_id!, {
                                propagate_to_columns: checked,
                              });
                              msg.success("已更新字段传播开关");
                              void loadDetail();
                            }}
                          />
                          <Button
                            size="small"
                            danger
                            icon={<DeleteOutlined />}
                            onClick={async () => {
                              await detachTag(tg.attachment_id!);
                              msg.success("已移除标签");
                              void loadDetail();
                              void loadSideData();
                            }}
                          >
                            移除
                          </Button>
                        </>
                      ) : tg.blocked && tg.block_id ? (
                        <Button
                          size="small"
                          icon={<UndoOutlined />}
                          onClick={async () => {
                            await unblockPropagation(tg.block_id!);
                            msg.success("已解除屏蔽，恢复标签传播");
                            void loadDetail();
                            void loadSideData();
                          }}
                        >
                          解除屏蔽
                        </Button>
                      ) : (
                        <Button
                          size="small"
                          icon={<StopOutlined />}
                          onClick={() => {
                            blockForm.resetFields();
                            setBlockTarget(tg);
                          }}
                        >
                          屏蔽传播
                        </Button>
                      )}
                    </div>
                  ) : null}
                </div>
              ))
            )}
          </Tabs.TabPane>

          <Tabs.TabPane tab={`业务术语 (${detail.terms.length})`} key="terms">
            <div className="td-section-bar">
              <span className="ui-muted">关联统一业务口径词条</span>
              {canEdit ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<LinkOutlined />}
                  onClick={() => setTermModalOpen(true)}
                >
                  关联术语
                </Button>
              ) : null}
            </div>
            <div className="ui-tag-flow">
              {detail.terms.length === 0 ? (
                <span className="ui-muted">暂无关联术语</span>
              ) : (
                detail.terms.map((tm) => (
                  <TagBadge
                    key={tm.id}
                    name={tm.abbreviation ? `${tm.name} (${tm.abbreviation})` : tm.name}
                    color="purple"
                    closable={canEdit && !!tm.link_id}
                    onClose={() => {
                      if (!tm.link_id) return;
                      void unlinkTerm(tm.link_id).then(() => {
                        msg.success("已取消术语关联");
                        void loadDetail();
                      });
                    }}
                    onClick={() => navigate(`/glossary?term_id=${tm.id}`)}
                  />
                ))
              )}
            </div>
          </Tabs.TabPane>

          <Tabs.TabPane tab="扩展属性 & DDL" key="props">
            <div style={{ marginBottom: 16 }}>
              <div className="dash-kpi-label" style={{ marginBottom: 8 }}>
                自定义扩展属性
              </div>
              {customAttrs.length === 0 ? (
                <span className="ui-muted">{EMPTY_TEXT}</span>
              ) : (
                <div className="kv-grid">
                  {customAttrs.map(([k, v]) => (
                    <div className="kv-item" key={k}>
                      <div className="kv-label">{k}</div>
                      <div className="kv-value">
                        {typeof v === "object" ? JSON.stringify(v) : String(v)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div>
              <div className="dash-kpi-label" style={{ marginBottom: 8 }}>
                DDL SQL
              </div>
              <pre className="td-code-box">{detail.ddl_sql || "-- 暂无 DDL 快照 --"}</pre>
            </div>
          </Tabs.TabPane>

          <Tabs.TabPane tab={`变更审计 (${audits.length})`} key="audit">
            {audits.length === 0 ? (
              <div className="ui-muted">暂无变更审计记录</div>
            ) : (
              audits.map((a) => (
                <div className="glossary-term-card" key={a.id}>
                  <div className="glossary-term-head">
                    <strong>{a.summary || a.entity_label}</strong>
                    <span className="ui-muted" style={{ fontSize: 12 }}>
                      @{a.actor_name} · {AUDIT_ACTION_LABELS[a.action] || a.action} ·{" "}
                      {formatDateTime(a.created_at)}
                    </span>
                  </div>
                  {a.changes && a.changes.length > 0 ? (
                    <div style={{ marginTop: 10 }}>
                      <AuditChangeList changes={a.changes} />
                    </div>
                  ) : null}
                </div>
              ))
            )}
          </Tabs.TabPane>
        </Tabs>
      </div>

      {/* 编辑表信息 */}
      <Modal
        title="编辑表元数据"
        visible={editTableOpen}
        onCancel={() => setEditTableOpen(false)}
        onOk={() => void tblForm.submit()}
        destroyOnClose
      >
        <Form
          form={tblForm}
          layout="vertical"
          onFinish={async (vals) => {
            try {
              await updateTable(detail.id, { ...vals, version: detail.version });
              msg.success("保存成功");
              setEditTableOpen(false);
              void loadDetail();
              void loadSideData();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="display_name" label="中文展示名">
            <Input maxLength={128} placeholder="例如：交易订单明细宽表" />
          </Form.Item>
          <Form.Item name="owner" label="负责人">
            <Input />
          </Form.Item>
          <Form.Item name="storage_format" label="存储格式 / 引擎">
            <Input />
          </Form.Item>
          <Form.Item name="description" label="表描述">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 新增/编辑字段 */}
      <Modal
        title={editingCol ? `编辑字段：${editingCol.name}` : "新增字段"}
        visible={colModalOpen}
        onCancel={() => setColModalOpen(false)}
        onOk={() => void colForm.submit()}
        destroyOnClose
      >
        <Form
          form={colForm}
          layout="vertical"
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
          <Form.Item name="name" label="字段名" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="data_type" label="字段类型" rules={[{ required: true }]}>
            <Input placeholder="例如 varchar(64) / bigint" />
          </Form.Item>
          <Form.Item name="comment" label="中文名">
            <Input maxLength={128} placeholder="例如：下单用户ID" />
          </Form.Item>
          <Form.Item name="description" label="字段说明">
            <Input.TextArea
              rows={3}
              maxLength={512}
              showCount
              autoSize={{ minRows: 3, maxRows: 8 }}
              placeholder="说明字段业务含义、取值口径与计算逻辑（最多 512 字符）"
            />
          </Form.Item>
          <Form.Item name="remark" label="备注">
            <Input.TextArea
              rows={2}
              maxLength={512}
              showCount
              autoSize={{ minRows: 2, maxRows: 6 }}
              placeholder="补充注意事项、特殊场景或维护说明（最多 512 字符）"
            />
          </Form.Item>
          <Form.Item name="is_primary_key" label="主键" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="is_nullable" label="允许为空" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="is_partition_key" label="分区键" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      {/* 挂载标签 */}
      <Modal
        title={`挂载标签 → ${tagTarget.name}`}
        visible={tagModalOpen}
        onCancel={() => setTagModalOpen(false)}
        onOk={() => void tagForm.submit()}
        destroyOnClose
      >
        <Form
          form={tagForm}
          layout="vertical"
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
              void loadSideData();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="classification_id" label="选择标签" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              options={allTags.map((c) => ({ value: c.id, label: c.name }))}
            />
          </Form.Item>
          {tagTarget.type === "table" ? (
            <>
              <Form.Item
                name="propagate_to_lineage"
                label="沿血缘向下游表自动传播"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Form.Item
                name="propagate_to_columns"
                label="向当前表所有字段自动传播"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
            </>
          ) : null}
        </Form>
      </Modal>

      {/* 屏蔽传播 */}
      <Modal
        title={`屏蔽传播标签：${blockTarget?.classification_name || ""}`}
        visible={!!blockTarget}
        onCancel={() => setBlockTarget(null)}
        onOk={() => void blockForm.submit()}
        destroyOnClose
      >
        <Form
          form={blockForm}
          layout="vertical"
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
              void loadSideData();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="reason" label="屏蔽原因">
            <Input.TextArea rows={2} placeholder="例如：已脱敏聚合，不再包含敏感明文" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 关联术语 */}
      <Modal
        title="关联业务术语"
        visible={termModalOpen}
        onCancel={() => setTermModalOpen(false)}
        onOk={() => void termForm.submit()}
        destroyOnClose
      >
        <Form
          form={termForm}
          layout="vertical"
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
          <Form.Item name="term_id" label="选择术语" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              options={allTerms.map((t) => ({
                value: t.id,
                label: `${t.category_name} / ${t.name}`,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
