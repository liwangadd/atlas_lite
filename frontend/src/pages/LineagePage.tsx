import { useCallback, useEffect, useState } from "react";
import { Button, Drawer, Form, Input, Modal, Select, Space, Table, Tag } from "antd";
import { DeleteOutlined, EditOutlined, PlusOutlined, ReloadOutlined } from "@ant-design/icons";
import { useNavigate, useSearchParams } from "react-router-dom";
import { fetchTables } from "../api/catalog";
import {
  createProcess,
  deleteEdge,
  deleteProcess,
  fetchLineageGraph,
  fetchProcesses,
  updateProcess,
} from "../api/lineage";
import {
  LineageGraphEdge,
  LineageGraphNode,
  LineageGraphResponse,
  LineageProcessRead,
  TableListItem,
} from "../api/types";
import { useAuth } from "../app/authContextValue";
import { EntityModal } from "../components/EntityModal";
import { LineageGraph } from "../components/LineageGraph";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { PROCESS_TYPE_LABELS, toLabelOptions } from "../utils/metaOptions";

export function LineagePage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { canEdit } = useAuth();
  const msg = useMessageApi();

  const initialTableId = params.get("table_id") ? Number(params.get("table_id")) : null;
  const [centerTableId, setCenterTableId] = useState<number | null>(initialTableId);
  const [direction, setDirection] = useState<"both" | "upstream" | "downstream">("both");
  const [depth, setDepth] = useState<number>(3);

  const [graph, setGraph] = useState<LineageGraphResponse>({ nodes: [], edges: [] });
  const [processes, setProcesses] = useState<LineageProcessRead[]>([]);
  const [allTables, setAllTables] = useState<TableListItem[]>([]);
  const [inspectProc, setInspectProc] = useState<LineageProcessRead | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingProc, setEditingProc] = useState<LineageProcessRead | null>(null);
  const [form] = Form.useForm();

  const loadAll = useCallback(async () => {
    try {
      const [g, procs, tbls] = await Promise.all([
        fetchLineageGraph({
          table_id: centerTableId || undefined,
          direction,
          depth,
        }),
        fetchProcesses(),
        fetchTables({ page: 1, page_size: 200 }),
      ]);
      setGraph(g);
      setProcesses(procs);
      setAllTables(tbls.items);
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  }, [centerTableId, direction, depth, msg]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleSelectNode = (node: LineageGraphNode) => {
    if (node.node_type === "table") {
      navigate(`/tables/${node.entity_id}`);
    } else {
      const found = processes.find((p) => p.id === node.entity_id) || null;
      setInspectProc(found);
    }
  };

  const handleDeleteEdge = (edge: LineageGraphEdge) => {
    const srcNode = graph.nodes.find((n) => n.id === edge.source);
    const dstNode = graph.nodes.find((n) => n.id === edge.target);
    const srcLabel = srcNode?.label || edge.source;
    const dstLabel = dstNode?.label || edge.target;
    Modal.confirm({
      title: "移除该血缘连线？",
      content: `${srcLabel} → ${dstLabel}，移除后对应血缘任务将不再关联此表；可在任务清单中重新添加。`,
      okType: "danger",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await deleteEdge(edge.edge_id);
          msg.success("已移除血缘连线");
          void loadAll();
        } catch (err) {
          msg.error(getErrorMessage(err));
        }
      },
    });
  };

  const procColumns = [
    {
      title: "任务名称",
      dataIndex: "name",
      key: "name",
      render: (val: string, row: LineageProcessRead) => (
        <span className="catalog-table-name" onClick={() => setInspectProc(row)}>
          {val}
        </span>
      ),
    },
    {
      title: "类型",
      dataIndex: "process_type",
      key: "process_type",
      width: 110,
      render: (v: string) => <Tag color="purple">{PROCESS_TYPE_LABELS[v] || v}</Tag>,
    },
    {
      title: "源表（Input）",
      key: "inputs",
      render: (_: unknown, row: LineageProcessRead) => row.input_table_names.join("、") || "—",
    },
    {
      title: "目标表（Output）",
      key: "outputs",
      render: (_: unknown, row: LineageProcessRead) => row.output_table_names.join("、") || "—",
    },
    {
      title: "负责人",
      dataIndex: "owner",
      key: "owner",
      width: 100,
    },
    ...(canEdit
      ? [
          {
            title: "操作",
            key: "actions",
            width: 100,
            render: (_: unknown, row: LineageProcessRead) => (
              <Space size={4}>
                <Button
                  type="text"
                  size="small"
                  icon={<EditOutlined />}
                  onClick={() => {
                    setEditingProc(row);
                    form.setFieldsValue(row);
                    setModalOpen(true);
                  }}
                />
                <Button
                  type="text"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  onClick={() => {
                    Modal.confirm({
                      title: `删除血缘任务「${row.name}」？`,
                      okType: "danger",
                      autoFocusButton: "cancel",
                      onOk: async () => {
                        await deleteProcess(row.id);
                        msg.success("已删除血缘任务");
                        void loadAll();
                      },
                    });
                  }}
                />
              </Space>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="page-shell">
      <PageHeader
        title="数据血缘工作台"
        extra={
          <>
            <Button icon={<ReloadOutlined />} onClick={() => void loadAll()}>
              刷新
            </Button>
            {canEdit ? (
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  setEditingProc(null);
                  form.resetFields();
                  form.setFieldsValue({ process_type: "sql" });
                  setModalOpen(true);
                }}
              >
                新增血缘任务
              </Button>
            ) : null}
          </>
        }
      />

      <div className="ui-card">
        <div className="lineage-controls-bar">
          <div className="lineage-controls-left">
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              style={{ width: 280 }}
              placeholder="全局血缘视图（可选定中心表）"
              value={centerTableId}
              options={allTables.map((t) => ({
                value: t.id,
                label: `${t.database_name}.${t.name}`,
              }))}
              onChange={(v) => setCenterTableId(v ?? null)}
            />
            <Select
              style={{ width: 130 }}
              value={direction}
              onChange={(v) => setDirection(v)}
              options={[
                { value: "both", label: "上下游双向" },
                { value: "upstream", label: "仅看上游" },
                { value: "downstream", label: "仅看下游" },
              ]}
            />
            <Select
              style={{ width: 110 }}
              value={depth}
              onChange={(v) => setDepth(v)}
              options={[1, 2, 3, 4, 5].map((d) => ({ value: d, label: `${d} 层深度` }))}
            />
          </div>
          <span className="ui-muted" style={{ fontSize: 12 }}>
            节点 {graph.nodes.length} · 连线 {graph.edges.length}
          </span>
        </div>
        <div className="lineage-canvas-wrap">
          <LineageGraph
            graph={graph}
            onSelectNode={handleSelectNode}
            height={500}
            canEdit={canEdit}
            onDeleteEdge={handleDeleteEdge}
          />
        </div>
      </div>

      <div className="ui-card">
        <div className="ui-card-header">
          <h2 className="ui-card-title">血缘任务清单 ({processes.length})</h2>
        </div>
        <Table
          rowKey="id"
          columns={procColumns}
          dataSource={processes}
          pagination={false}
          scroll={{ x: "max-content" }}
        />
      </div>

      <Drawer
        title={inspectProc?.name || "任务详情"}
        visible={!!inspectProc}
        width={520}
        onClose={() => setInspectProc(null)}
      >
        {inspectProc ? (
          <div className="page-shell">
            <div>
              <Tag color="purple">
                {PROCESS_TYPE_LABELS[inspectProc.process_type] || inspectProc.process_type}
              </Tag>
              <span className="ui-muted" style={{ marginLeft: 8 }}>
                负责人：{inspectProc.owner || "—"}
              </span>
            </div>
            <div>{inspectProc.description || "暂无任务说明"}</div>
            <div>
              <div className="ui-section-label" style={{ marginBottom: 6 }}>
                上游输入表
              </div>
              <div className="ui-tag-flow">
                {inspectProc.input_table_names.map((n) => (
                  <Tag key={n}>{n}</Tag>
                ))}
              </div>
            </div>
            <div>
              <div className="ui-section-label" style={{ marginBottom: 6 }}>
                下游输出表
              </div>
              <div className="ui-tag-flow">
                {inspectProc.output_table_names.map((n) => (
                  <Tag color="blue" key={n}>
                    {n}
                  </Tag>
                ))}
              </div>
            </div>
            <div>
              <div className="ui-section-label" style={{ marginBottom: 6 }}>
                转换 SQL
              </div>
              <pre className="td-code-box">{inspectProc.sql_text || "-- 暂无 SQL --"}</pre>
            </div>
          </div>
        ) : null}
      </Drawer>

      <EntityModal
        open={modalOpen}
        title={editingProc ? "编辑血缘任务" : "新增血缘任务"}
        icon={editingProc ? <EditOutlined /> : <PlusOutlined />}
        tone={editingProc ? "brand" : "purple"}
        form={form}
        okText={editingProc ? "保存修改" : "创建任务"}
        width={640}
        onCancel={() => setModalOpen(false)}
        onFinish={async (vals) => {
          try {
            if (editingProc) {
              await updateProcess(editingProc.id, { ...vals, version: editingProc.version });
              msg.success("血缘任务已更新");
            } else {
              await createProcess(vals);
              msg.success("血缘任务已创建");
            }
            setModalOpen(false);
            void loadAll();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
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
        <Form.Item name="input_table_ids" label="源表（Input）" className="form-span-full">
          <Select
            mode="multiple"
            showSearch
            optionFilterProp="label"
            placeholder="选择上游输入表"
            options={allTables.map((t) => ({
              value: t.id,
              label: `${t.database_name}.${t.name}`,
            }))}
          />
        </Form.Item>
        <Form.Item name="output_table_ids" label="目标表（Output）" className="form-span-full">
          <Select
            mode="multiple"
            showSearch
            optionFilterProp="label"
            placeholder="选择下游输出表"
            options={allTables.map((t) => ({
              value: t.id,
              label: `${t.database_name}.${t.name}`,
            }))}
          />
        </Form.Item>
        <Form.Item name="description" label="描述说明" className="form-span-full">
          <Input.TextArea rows={2} maxLength={512} showCount />
        </Form.Item>
        <Form.Item name="sql_text" label="转换逻辑 SQL" className="form-span-full">
          <Input.TextArea rows={4} className="ingestion-ddl-area" />
        </Form.Item>
      </EntityModal>
    </div>
  );
}
