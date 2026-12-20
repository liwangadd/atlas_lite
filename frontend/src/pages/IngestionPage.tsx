import { useCallback, useEffect, useState } from "react";
import { Button, Form, Input, Select, Space, Switch, Table, Tabs, Tag, Upload } from "antd";
import type { UploadFile } from "antd";
import {
  CloudDownloadOutlined,
  CloudUploadOutlined,
  FileTextOutlined,
  InboxOutlined,
  PlayCircleOutlined,
} from "@ant-design/icons";
import { fetchDatabases } from "../api/catalog";
import {
  commitDdlTables,
  downloadExportFile,
  parseDdlSql,
  uploadImportFile,
} from "../api/ingestion";
import { BatchImportSummary, DatabaseRead, DdlParsedTable, DdlParseResponse } from "../api/types";
import { useAuth } from "../app/authContextValue";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT } from "../utils/format";
import { TABLE_TYPE_LABELS } from "../utils/metaOptions";

const SAMPLE_DDL = `CREATE EXTERNAL TABLE ods.ods_sample_order (
  order_id BIGINT NOT NULL COMMENT '订单ID',
  user_id BIGINT NOT NULL COMMENT '用户ID',
  amount DECIMAL(12,2) COMMENT '订单金额',
  dt STRING COMMENT '分区日期'
) COMMENT '示例订单表'
PARTITIONED BY (dt STRING COMMENT '分区日期')
STORED AS PARQUET;`;

export function IngestionPage() {
  const { canEdit } = useAuth();
  const msg = useMessageApi();

  const [databases, setDatabases] = useState<DatabaseRead[]>([]);
  const [loadingMeta, setLoadingMeta] = useState(true);

  const [sqlText, setSqlText] = useState(SAMPLE_DDL);
  const [parsing, setParsing] = useState(false);
  const [parsed, setParsed] = useState<DdlParseResponse | null>(null);
  const [commitForm] = Form.useForm();
  const [committing, setCommitting] = useState(false);
  const [summary, setSummary] = useState<BatchImportSummary | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [importForm] = Form.useForm();

  const [exportForm] = Form.useForm();
  const [exporting, setExporting] = useState(false);

  const loadMeta = useCallback(async () => {
    setLoadingMeta(true);
    try {
      setDatabases(await fetchDatabases());
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setLoadingMeta(false);
    }
  }, [msg]);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  const dbOptions = databases.map((d) => ({
    value: d.id,
    label: `${d.data_source_name} / ${d.name}`,
  }));

  const handleParse = async () => {
    if (!sqlText.trim()) {
      msg.warning("请先粘贴 CREATE TABLE / VIEW 语句");
      return;
    }
    setParsing(true);
    try {
      const res = await parseDdlSql(sqlText);
      setParsed(res);
      setSummary(null);
      if (res.tables.length === 0) {
        msg.warning("未解析出可导入的表定义");
      } else {
        msg.success(`解析完成：识别 ${res.tables.length} 张表`);
      }
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setParsing(false);
    }
  };

  const handleCommit = async () => {
    if (!parsed || parsed.tables.length === 0) return;
    try {
      const vals = await commitForm.validateFields();
      setCommitting(true);
      const res = await commitDdlTables({
        database_id: vals.database_id,
        owner: vals.owner || undefined,
        overwrite_existing: !!vals.overwrite_existing,
        tables: parsed.tables,
      });
      setSummary(res);
      msg.success("DDL 导入完成");
    } catch (err) {
      if (err && typeof err === "object" && "errorFields" in err) return;
      msg.error(getErrorMessage(err));
    } finally {
      setCommitting(false);
    }
  };

  const handleUpload = async () => {
    if (!file) {
      msg.warning("请先选择要导入的文件");
      return;
    }
    try {
      const vals = await importForm.validateFields();
      setUploading(true);
      const res = await uploadImportFile(
        vals.database_id,
        file,
        !!vals.overwrite_existing,
        vals.owner || undefined,
      );
      setSummary(res);
      msg.success("批量导入完成");
    } catch (err) {
      if (err && typeof err === "object" && "errorFields" in err) return;
      msg.error(getErrorMessage(err));
    } finally {
      setUploading(false);
    }
  };

  const handleExport = async () => {
    try {
      const vals = await exportForm.validateFields();
      setExporting(true);
      await downloadExportFile(vals.fmt, vals.database_id || undefined);
      msg.success("导出文件已开始下载");
    } catch (err) {
      if (err && typeof err === "object" && "errorFields" in err) return;
      msg.error(getErrorMessage(err));
    } finally {
      setExporting(false);
    }
  };

  const previewColumns = [
    {
      title: "表名",
      dataIndex: "name",
      key: "name",
      render: (val: string, row: DdlParsedTable) => (
        <div>
          <span className="catalog-table-name">{val}</span>
          {row.display_name ? <div className="catalog-table-sub">{row.display_name}</div> : null}
        </div>
      ),
    },
    {
      title: "类型",
      dataIndex: "table_type",
      key: "table_type",
      width: 110,
      render: (val: string) => <Tag>{TABLE_TYPE_LABELS[val] || val}</Tag>,
    },
    {
      title: "字段预览",
      key: "columns",
      render: (_: unknown, row: DdlParsedTable) =>
        row.columns.length === 0 ? (
          <span className="ui-muted">{EMPTY_TEXT}</span>
        ) : (
          <span className="ui-muted">
            {row.columns
              .slice(0, 4)
              .map((c) => `${c.name} ${c.data_type}`)
              .join("、")}
          </span>
        ),
    },
    {
      title: "描述",
      dataIndex: "description",
      key: "description",
      render: (val?: string | null) => val || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
  ];

  const summaryBlock = summary ? (
    <div className="ui-card ui-card-pad">
      <div className="ui-card-title">导入结果</div>
      <div className="kv-grid ingestion-block-gap">
        <div className="kv-item">
          <div className="kv-label">新增表</div>
          <div className="kv-value">{summary.created_tables}</div>
        </div>
        <div className="kv-item">
          <div className="kv-label">更新表</div>
          <div className="kv-value">{summary.updated_tables}</div>
        </div>
        <div className="kv-item">
          <div className="kv-label">跳过表</div>
          <div className="kv-value">{summary.skipped_tables}</div>
        </div>
        <div className="kv-item">
          <div className="kv-label">新增字段</div>
          <div className="kv-value">{summary.created_columns}</div>
        </div>
      </div>
      {summary.errors.length > 0 ? (
        <div className="ingestion-block-gap">
          {summary.errors.map((e) => (
            <div key={e} className="ui-muted">
              {e}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  ) : null;

  return (
    <div className="page-shell">
      <PageHeader
        title="导入与导出 (Ingestion)"
        subtitle="支持 CREATE TABLE DDL 解析预览、Excel / CSV / JSON 批量导入与元数据导出"
        extra={
          <Button
            icon={<CloudUploadOutlined />}
            onClick={() => void loadMeta()}
            loading={loadingMeta}
          >
            刷新数据库列表
          </Button>
        }
      />

      {!canEdit ? (
        <div className="ui-card ui-card-pad">
          <span className="ui-muted">
            当前角色为只读访客，仅可使用元数据导出功能；导入需管理员或数据管家权限。
          </span>
        </div>
      ) : null}

      <div className="ui-card ui-card-pad">
        <Tabs defaultActiveKey="ddl">
          <Tabs.TabPane tab="DDL 一键解析导入" key="ddl" disabled={!canEdit}>
            <div className="ingestion-grid">
              <div>
                <div className="ingestion-block-label">
                  <FileTextOutlined /> 粘贴 CREATE TABLE / VIEW 语句
                </div>
                <Input.TextArea
                  className="ingestion-ddl-area"
                  rows={14}
                  value={sqlText}
                  onChange={(e) => setSqlText(e.target.value)}
                  placeholder="CREATE TABLE ..."
                />
                <Space size={8} className="ingestion-action-bar">
                  <Button
                    type="primary"
                    icon={<PlayCircleOutlined />}
                    loading={parsing}
                    onClick={() => void handleParse()}
                  >
                    解析预览
                  </Button>
                  <Button
                    onClick={() => {
                      setSqlText("");
                      setParsed(null);
                    }}
                  >
                    清空
                  </Button>
                </Space>
              </div>

              <div>
                <div className="ingestion-block-label">
                  解析结果预览（{parsed?.tables.length ?? 0} 张表）
                </div>
                {parsed && parsed.warnings.length > 0 ? (
                  <div className="ingestion-warn-list">
                    {parsed.warnings.map((w) => (
                      <div key={w} className="ui-muted">
                        {w}
                      </div>
                    ))}
                  </div>
                ) : null}
                <Table
                  rowKey="name"
                  size="small"
                  columns={previewColumns}
                  dataSource={parsed?.tables || []}
                  pagination={false}
                  scroll={{ x: "max-content" }}
                  locale={{ emptyText: "解析后在此预览将要入库的表与字段" }}
                />

                {parsed && parsed.tables.length > 0 ? (
                  <Form
                    form={commitForm}
                    layout="vertical"
                    initialValues={{ overwrite_existing: false }}
                  >
                    <div className="ingestion-grid ingestion-import-form-gap">
                      <Form.Item
                        name="database_id"
                        label="导入目标数据库"
                        rules={[{ required: true, message: "请选择目标数据库" }]}
                      >
                        <Select showSearch optionFilterProp="label" options={dbOptions} />
                      </Form.Item>
                      <Form.Item name="owner" label="负责人（可选）">
                        <Input placeholder="例如 ddl_bot" />
                      </Form.Item>
                    </div>
                    <Form.Item
                      name="overwrite_existing"
                      label="同名表覆盖更新"
                      valuePropName="checked"
                    >
                      <Switch />
                    </Form.Item>
                    <Button type="primary" loading={committing} onClick={() => void handleCommit()}>
                      确认导入 {parsed.tables.length} 张表
                    </Button>
                  </Form>
                ) : null}
              </div>
            </div>
          </Tabs.TabPane>

          <Tabs.TabPane tab="Excel / CSV / JSON 批量导入" key="file" disabled={!canEdit}>
            <Form form={importForm} layout="vertical" initialValues={{ overwrite_existing: false }}>
              <div className="ingestion-grid">
                <Form.Item
                  name="database_id"
                  label="导入目标数据库"
                  rules={[{ required: true, message: "请选择目标数据库" }]}
                >
                  <Select showSearch optionFilterProp="label" options={dbOptions} />
                </Form.Item>
                <Form.Item name="owner" label="负责人（可选）">
                  <Input placeholder="例如 batch_import" />
                </Form.Item>
              </div>
              <Form.Item name="overwrite_existing" label="同名表覆盖更新" valuePropName="checked">
                <Switch />
              </Form.Item>
              <Form.Item label="上传文件（.xlsx / .csv / .json）">
                <Upload.Dragger
                  accept=".xlsx,.csv,.json"
                  maxCount={1}
                  fileList={
                    file ? [{ uid: "-1", name: file.name, status: "done" } as UploadFile] : []
                  }
                  beforeUpload={(f) => {
                    setFile(f as File);
                    return false;
                  }}
                  onRemove={() => {
                    setFile(null);
                  }}
                >
                  <p className="dash-kpi-label">
                    <InboxOutlined /> 点击或拖拽文件到此处上传
                  </p>
                  <p className="ui-muted">
                    表头示例：table_name, table_type, table_description, column_name, data_type,
                    column_comment, column_description, column_remark, is_primary_key, is_nullable
                  </p>
                </Upload.Dragger>
              </Form.Item>
              <Button type="primary" loading={uploading} onClick={() => void handleUpload()}>
                开始导入
              </Button>
            </Form>
          </Tabs.TabPane>

          <Tabs.TabPane tab="元数据导出" key="export">
            <Form form={exportForm} layout="vertical" initialValues={{ fmt: "json" }}>
              <div className="ingestion-grid">
                <Form.Item name="fmt" label="导出格式" rules={[{ required: true }]}>
                  <Select
                    options={[
                      { value: "json", label: "JSON（完整字段元数据）" },
                      { value: "csv", label: "CSV（扁平表头）" },
                      { value: "xlsx", label: "Excel (.xlsx)" },
                    ]}
                  />
                </Form.Item>
                <Form.Item name="database_id" label="限定数据库（可选，留空导出全部）">
                  <Select allowClear showSearch optionFilterProp="label" options={dbOptions} />
                </Form.Item>
              </div>
              <Button
                type="primary"
                icon={<CloudDownloadOutlined />}
                loading={exporting}
                onClick={() => void handleExport()}
              >
                导出元数据
              </Button>
            </Form>
          </Tabs.TabPane>
        </Tabs>
      </div>

      {summaryBlock}
    </div>
  );
}
