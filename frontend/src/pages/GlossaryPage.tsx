import { useCallback, useEffect, useState } from "react";
import { Button, Form, Input, Modal, Select, Space, Tag } from "antd";
import {
  DeleteOutlined,
  EditOutlined,
  FolderAddOutlined,
  LinkOutlined,
  PlusOutlined,
} from "@ant-design/icons";
import { useNavigate, useSearchParams } from "react-router-dom";
import { fetchTables } from "../api/catalog";
import {
  createGlossaryCategory,
  createGlossaryTerm,
  deleteGlossaryTerm,
  fetchGlossaryCategories,
  fetchGlossaryTerms,
  linkTerm,
  unlinkTerm,
  updateGlossaryTerm,
} from "../api/glossary";
import { GlossaryCategoryRead, GlossaryTermRead, TableListItem } from "../api/types";
import { useAuth } from "../app/authContextValue";
import { PageEmpty } from "../components/PageEmpty";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";

export function GlossaryPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const highlightTermId = params.get("term_id") ? Number(params.get("term_id")) : null;
  const { canEdit } = useAuth();
  const msg = useMessageApi();

  const [categories, setCategories] = useState<GlossaryCategoryRead[]>([]);
  const [selectedCatId, setSelectedCatId] = useState<number | null>(null);
  const [terms, setTerms] = useState<GlossaryTermRead[]>([]);
  const [allTables, setAllTables] = useState<TableListItem[]>([]);

  const [catModal, setCatModal] = useState(false);
  const [termModal, setTermModal] = useState(false);
  const [editingTerm, setEditingTerm] = useState<GlossaryTermRead | null>(null);
  const [linkTargetTerm, setLinkTargetTerm] = useState<GlossaryTermRead | null>(null);

  const [catForm] = Form.useForm();
  const [termForm] = Form.useForm();
  const [linkForm] = Form.useForm();

  const loadAll = useCallback(async () => {
    try {
      const [cats, tms, tbls] = await Promise.all([
        fetchGlossaryCategories(),
        fetchGlossaryTerms(selectedCatId ? { category_id: selectedCatId } : undefined),
        fetchTables({ page: 1, page_size: 200 }),
      ]);
      setCategories(cats);
      setTerms(tms);
      setAllTables(tbls.items);
    } catch (err) {
      msg.error(getErrorMessage(err));
    }
  }, [selectedCatId, msg]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!highlightTermId) return;
    const el = document.getElementById(`glossary-term-${highlightTermId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlightTermId, terms]);

  return (
    <div className="page-shell">
      <PageHeader
        title="业务术语表 (Glossary)"
        subtitle="统一核心指标口径与业务名词定义，建立与数据表的双向关联"
        extra={
          canEdit ? (
            <>
              <Button icon={<FolderAddOutlined />} onClick={() => setCatModal(true)}>
                新建分类
              </Button>
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  setEditingTerm(null);
                  termForm.resetFields();
                  if (selectedCatId) termForm.setFieldsValue({ category_id: selectedCatId });
                  setTermModal(true);
                }}
              >
                新建术语
              </Button>
            </>
          ) : null
        }
      />

      <div className="split-panel-layout">
        <div className="ui-card">
          <div className="ui-card-header">
            <h2 className="ui-card-title">术语分类</h2>
          </div>
          <div className="split-list-body">
            <div
              className={`split-list-item ${!selectedCatId ? "split-list-item-active" : ""}`}
              onClick={() => setSelectedCatId(null)}
            >
              <span>全部术语</span>
              <span className="ui-muted" style={{ fontSize: 12 }}>
                {categories.reduce((acc, c) => acc + c.term_count, 0)}
              </span>
            </div>
            {categories.map((cat) => (
              <div
                key={cat.id}
                className={`split-list-item ${selectedCatId === cat.id ? "split-list-item-active" : ""}`}
                onClick={() => setSelectedCatId(cat.id)}
              >
                <span>{cat.name}</span>
                <span className="ui-muted" style={{ fontSize: 12 }}>
                  {cat.term_count}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div>
          {terms.length === 0 ? (
            <div className="ui-card">
              <PageEmpty title="暂无业务术语" description="点击右上角「新建术语」录入指标口径" />
            </div>
          ) : (
            terms.map((tm) => (
              <div
                id={`glossary-term-${tm.id}`}
                className={`glossary-term-card ${tm.id === highlightTermId ? "glossary-term-card-highlight" : ""}`}
                key={tm.id}
              >
                <div className="glossary-term-head">
                  <Space size={8}>
                    <span className="glossary-term-name">{tm.name}</span>
                    {tm.abbreviation ? <Tag color="purple">{tm.abbreviation}</Tag> : null}
                    <Tag>{tm.category_name}</Tag>
                  </Space>
                  {canEdit ? (
                    <Space size={4}>
                      <Button
                        size="small"
                        icon={<LinkOutlined />}
                        onClick={() => {
                          linkForm.resetFields();
                          setLinkTargetTerm(tm);
                        }}
                      >
                        关联表
                      </Button>
                      <Button
                        type="text"
                        size="small"
                        icon={<EditOutlined />}
                        onClick={() => {
                          setEditingTerm(tm);
                          termForm.setFieldsValue(tm);
                          setTermModal(true);
                        }}
                      />
                      <Button
                        type="text"
                        size="small"
                        danger
                        icon={<DeleteOutlined />}
                        onClick={() => {
                          Modal.confirm({
                            title: `删除术语「${tm.name}」？`,
                            okType: "danger",
                            autoFocusButton: "cancel",
                            onOk: async () => {
                              await deleteGlossaryTerm(tm.id);
                              msg.success("已删除术语");
                              void loadAll();
                            },
                          });
                        }}
                      />
                    </Space>
                  ) : null}
                </div>

                {tm.short_description ? (
                  <div className="glossary-term-desc">{tm.short_description}</div>
                ) : null}
                {tm.long_description ? (
                  <div className="ui-muted" style={{ marginTop: 6, fontSize: 13 }}>
                    {tm.long_description}
                  </div>
                ) : null}
                {tm.usage_example ? (
                  <pre className="td-code-box" style={{ marginTop: 8 }}>
                    {tm.usage_example}
                  </pre>
                ) : null}

                <div className="glossary-linked-box">
                  <span className="ui-muted" style={{ fontSize: 12, marginRight: 8 }}>
                    关联资产 ({tm.linked_count})：
                  </span>
                  {tm.linked_assets.length === 0 ? (
                    <span className="ui-muted" style={{ fontSize: 12 }}>
                      暂未绑定表
                    </span>
                  ) : (
                    tm.linked_assets.map((asset) => (
                      <Tag
                        key={asset.link_id}
                        closable={canEdit}
                        onClose={(e) => {
                          e.preventDefault();
                          void unlinkTerm(asset.link_id).then(() => {
                            msg.success("已取消关联");
                            void loadAll();
                          });
                        }}
                        style={{ cursor: "pointer" }}
                        onClick={() => navigate(`/tables/${asset.table_id}`)}
                      >
                        {asset.database_name}.{asset.entity_name}
                      </Tag>
                    ))
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* 新建分类 */}
      <Modal
        title="新建术语分类"
        visible={catModal}
        onCancel={() => setCatModal(false)}
        onOk={() => void catForm.submit()}
        destroyOnClose
      >
        <Form
          form={catForm}
          layout="vertical"
          onFinish={async (vals) => {
            try {
              await createGlossaryCategory(vals);
              msg.success("分类创建成功");
              setCatModal(false);
              catForm.resetFields();
              void loadAll();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="name" label="分类名称" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="description" label="分类说明">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 新建/编辑术语 */}
      <Modal
        title={editingTerm ? "编辑业务术语" : "新建业务术语"}
        visible={termModal}
        onCancel={() => setTermModal(false)}
        onOk={() => void termForm.submit()}
        destroyOnClose
      >
        <Form
          form={termForm}
          layout="vertical"
          onFinish={async (vals) => {
            try {
              if (editingTerm) {
                await updateGlossaryTerm(editingTerm.id, { ...vals, version: editingTerm.version });
                msg.success("术语已更新");
              } else {
                await createGlossaryTerm(vals);
                msg.success("术语已创建");
              }
              setTermModal(false);
              void loadAll();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="category_id" label="所属分类" rules={[{ required: true }]}>
            <Select options={categories.map((c) => ({ value: c.id, label: c.name }))} />
          </Form.Item>
          <Form.Item name="name" label="术语名称" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="abbreviation" label="英文缩写">
            <Input placeholder="例如 GMV / DAU" />
          </Form.Item>
          <Form.Item name="short_description" label="简短摘要">
            <Input />
          </Form.Item>
          <Form.Item name="long_description" label="详细定义">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="usage_example" label="口径公式 / SQL 示例">
            <Input.TextArea rows={2} className="ingestion-ddl-area" />
          </Form.Item>
          <Form.Item name="owner" label="负责人">
            <Input />
          </Form.Item>
        </Form>
      </Modal>

      {/* 关联表 */}
      <Modal
        title={`关联数据表 → ${linkTargetTerm?.name || ""}`}
        visible={!!linkTargetTerm}
        onCancel={() => setLinkTargetTerm(null)}
        onOk={() => void linkForm.submit()}
        destroyOnClose
      >
        <Form
          form={linkForm}
          layout="vertical"
          onFinish={async (vals) => {
            if (!linkTargetTerm) return;
            try {
              await linkTerm({
                term_id: linkTargetTerm.id,
                entity_type: "table",
                entity_id: vals.table_id,
              });
              msg.success("关联成功");
              setLinkTargetTerm(null);
              void loadAll();
            } catch (err) {
              msg.error(getErrorMessage(err));
            }
          }}
        >
          <Form.Item name="table_id" label="选择目标表" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              options={allTables.map((t) => ({
                value: t.id,
                label: `${t.database_name}.${t.name}`,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
