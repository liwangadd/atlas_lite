import { ReactNode, useState } from "react";
import { Button, Form, Modal, Space } from "antd";
import type { FormInstance } from "antd";
import { CloseOutlined } from "@ant-design/icons";

type EntityModalTone = "brand" | "success" | "warning" | "purple";

interface EntityModalProps {
  open: boolean;
  title: string;
  tone?: EntityModalTone;
  icon?: ReactNode;
  /** 表单实例，由调用方创建以便复用同一套校验与提交流程。 */
  form: FormInstance;
  /** 表单初始值，例如类型字段的默认值。 */
  initialValues?: Record<string, unknown>;
  okText?: string;
  cancelText?: string;
  width?: number | string;
  destructive?: boolean;
  onCancel: () => void;
  /** 校验通过后触发；返回 Promise 时自动管理提交中的禁用与加载态。 */
  onFinish: (values: any) => Promise<void> | void;
  children: ReactNode;
}

/**
 * 实体表单弹窗的统一骨架：头部（图标 + 标题）、扁平表单、底部操作区。
 * 统一负责提交中禁用关闭与重复提交、关闭时重置表单状态；
 * 字段校验由 antd 字段级错误直接呈现，不再额外弹出提示。
 */
export function EntityModal({
  open,
  title,
  tone = "brand",
  icon,
  form,
  initialValues,
  okText = "保存",
  cancelText = "取消",
  width = 600,
  destructive = false,
  onCancel,
  onFinish,
  children,
}: EntityModalProps) {
  const [submitting, setSubmitting] = useState(false);

  const handleCancel = () => {
    if (submitting) return;
    form.resetFields();
    setSubmitting(false);
    onCancel();
  };

  const handleFinish = (values: any) => {
    setSubmitting(true);
    Promise.resolve(onFinish(values)).finally(() => setSubmitting(false));
  };

  const heading = (
    <div className="entity-modal-heading">
      {icon ? (
        <span className={`entity-modal-icon entity-modal-icon--${tone}`} aria-hidden="true">
          {icon}
        </span>
      ) : null}
      <span className="entity-modal-heading-title">{title}</span>
    </div>
  );

  const footer = (
    <div className="entity-modal-footer">
      <Space size={8}>
        <Button onClick={handleCancel} disabled={submitting}>
          {cancelText}
        </Button>
        <Button
          type="primary"
          danger={destructive}
          loading={submitting}
          onClick={() => form.submit()}
        >
          {okText}
        </Button>
      </Space>
    </div>
  );

  return (
    <Modal
      className="entity-modal"
      visible={open}
      title={heading}
      footer={footer}
      width={width}
      centered
      destroyOnClose
      maskClosable={!submitting}
      closable={!submitting}
      keyboard={!submitting}
      onCancel={handleCancel}
      closeIcon={<CloseOutlined />}
    >
      <Form
        form={form}
        layout="vertical"
        requiredMark
        initialValues={initialValues}
        onFinish={handleFinish}
        className="entity-modal-form"
      >
        {children}
      </Form>
    </Modal>
  );
}
