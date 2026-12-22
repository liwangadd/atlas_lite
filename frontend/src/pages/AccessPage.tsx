import { useCallback, useEffect, useState } from "react";
import { Button, Form, Input, Modal, Select, Space, Table, Tag } from "antd";
import {
  DeleteOutlined,
  EditOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
} from "@ant-design/icons";
import { createIpBinding, deleteIpBinding, fetchIpBindings, updateIpBinding } from "../api/access";
import { IpBindingRead } from "../api/types";
import { useAccess } from "../app/accessContextValue";
import { EntityModal } from "../components/EntityModal";
import { PageHeader } from "../components/PageHeader";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { EMPTY_TEXT, formatDateTime } from "../utils/format";
import { ROLE_LABELS, USER_ROLES } from "../utils/metaOptions";

export function AccessPage() {
  const { isAdmin, access } = useAccess();
  const msg = useMessageApi();
  const [form] = Form.useForm();

  const [bindings, setBindings] = useState<IpBindingRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<IpBindingRead | null>(null);

  const loadBindings = useCallback(async () => {
    if (!isAdmin) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      setBindings(await fetchIpBindings());
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [isAdmin, msg]);

  useEffect(() => {
    void loadBindings();
  }, [loadBindings]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ role: "meta_reader", remark: "" });
    setModalOpen(true);
  };

  const openEdit = (row: IpBindingRead) => {
    setEditing(row);
    form.setFieldsValue({
      ip_address: row.ip_address,
      role: row.role,
      remark: row.remark || "",
    });
    setModalOpen(true);
  };

  const handleDelete = (row: IpBindingRead) => {
    Modal.confirm({
      title: `解除 IP「${row.ip_address}」的角色绑定？`,
      content: "解除后该来源 IP 将无法访问平台，除非重新绑定角色。",
      okType: "danger",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await deleteIpBinding(row.id);
          msg.success("已解除 IP 绑定");
          void loadBindings();
        } catch (err) {
          msg.error(getErrorMessage(err));
        }
      },
    });
  };

  const columns = [
    {
      title: "IP 地址",
      dataIndex: "ip_address",
      key: "ip_address",
      render: (value: string) => <span className="mono-text">{value}</span>,
    },
    {
      title: "角色",
      dataIndex: "role",
      key: "role",
      width: 150,
      render: (value: string) => (
        <Tag color={value === "admin" ? "red" : value === "meta_mgr" ? "blue" : "default"}>
          {ROLE_LABELS[value] || value}
        </Tag>
      ),
    },
    {
      title: "备注",
      dataIndex: "remark",
      key: "remark",
      render: (value?: string | null) => value || <span className="ui-muted">{EMPTY_TEXT}</span>,
    },
    {
      title: "更新时间",
      dataIndex: "updated_at",
      key: "updated_at",
      width: 170,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: "操作",
      key: "actions",
      width: 170,
      render: (_: unknown, row: IpBindingRead) => (
        <Space size={4}>
          <Button size="small" icon={<EditOutlined />} onClick={() => openEdit(row)}>
            编辑
          </Button>
          <Button size="small" danger icon={<DeleteOutlined />} onClick={() => handleDelete(row)}>
            删除
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div className="page-shell">
      <PageHeader
        title="IP 访问控制"
        extra={
          isAdmin ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新增 IP 绑定
            </Button>
          ) : null
        }
      />

      {!isAdmin ? (
        <div className="ui-card ui-card-pad">
          <span className="ui-muted">
            当前来源 IP（{access?.ip}）角色为 {ROLE_LABELS[access?.role || ""] || access?.role}
            ，仅管理员（admin）可管理 IP 角色绑定。
          </span>
        </div>
      ) : (
        <div className="ui-card ui-card-pad">
          <div className="ui-section-label">
            已绑定来源 IP（{bindings.length}）· 请求方角色由来源 IP 唯一决定
          </div>
          <Table
            rowKey="id"
            loading={loading}
            columns={columns}
            dataSource={bindings}
            pagination={false}
            locale={{ emptyText: "尚未绑定任何来源 IP" }}
          />
        </div>
      )}

      <EntityModal
        open={modalOpen}
        title={editing ? "编辑 IP 绑定" : "新增 IP 绑定"}
        icon={<SafetyCertificateOutlined />}
        form={form}
        okText={editing ? "保存修改" : "绑定 IP"}
        onCancel={() => setModalOpen(false)}
        onFinish={async (vals: { ip_address?: string; role: string; remark?: string }) => {
          try {
            if (editing) {
              await updateIpBinding(editing.id, {
                role: vals.role,
                remark: vals.remark?.trim() || undefined,
              });
              msg.success("已更新 IP 绑定");
            } else {
              await createIpBinding({
                ip_address: String(vals.ip_address || "").trim(),
                role: vals.role,
                remark: vals.remark?.trim() || undefined,
              });
              msg.success("已绑定 IP 角色");
            }
            setModalOpen(false);
            void loadBindings();
          } catch (err) {
            msg.error(getErrorMessage(err));
          }
        }}
      >
        <Form.Item
          name="ip_address"
          label="来源 IP"
          rules={[{ required: true, whitespace: true, message: "请输入 IPv4 或 IPv6 地址" }]}
          extra={
            editing
              ? "IP 地址为绑定主键，如需更换请删除后重新绑定。"
              : "支持 IPv4 / IPv6，例如 10.0.0.18 或 ::1。"
          }
        >
          <Input placeholder="例如 10.0.0.18" disabled={Boolean(editing)} allowClear={!editing} />
        </Form.Item>
        <Form.Item name="role" label="绑定角色" rules={[{ required: true, message: "请选择角色" }]}>
          <Select
            options={USER_ROLES.map((role) => ({
              value: role,
              label: `${ROLE_LABELS[role] || role}（${role}）`,
            }))}
          />
        </Form.Item>
        <Form.Item name="remark" label="备注">
          <Input placeholder="可选，例如：数据治理组成员办公网出口 IP" maxLength={255} allowClear />
        </Form.Item>
      </EntityModal>
    </div>
  );
}
