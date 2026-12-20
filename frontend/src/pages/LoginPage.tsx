import { useState } from "react";
import { Button, Form, Input } from "antd";
import {
  ApartmentOutlined,
  CloudUploadOutlined,
  DatabaseOutlined,
  LockOutlined,
  SearchOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../app/authContextValue";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";

export function LoginPage() {
  const [form] = Form.useForm();
  const [submitting, setSubmitting] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const msg = useMessageApi();

  const doLogin = async (username: string, password: string) => {
    setSubmitting(true);
    try {
      await login(username, password);
      msg.success("登录成功");
      const from = (location.state as { from?: { pathname: string; search: string } } | null)?.from;
      navigate(from ? `${from.pathname}${from.search}` : "/catalog", { replace: true });
    } catch (err) {
      msg.error(getErrorMessage(err, "登录失败"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="login-brand-panel">
        <div className="login-deco-circle-a" />
        <div className="login-deco-circle-b" />

        <div className="login-brand-badge">
          <div className="login-brand-badge-icon">A</div>
          <span>Atlas Lite</span>
        </div>

        <div>
          <h1 className="login-hero-title">
            清晰、可追溯的
            <br />
            数据库元数据工作台
          </h1>
          <p className="login-hero-desc">
            统一管理数据源、库表字段、分级分类标签与双通道传播、表级血缘图、业务术语表与变更审计。
          </p>
          <div className="login-feature-list">
            <div className="login-feature-item">
              <span className="login-feature-icon">
                <DatabaseOutlined />
              </span>
              目录树与内联字段编辑
            </div>
            <div className="login-feature-item">
              <span className="login-feature-icon">
                <SearchOutlined />
              </span>
              Cmd/Ctrl+K 多维全局检索
            </div>
            <div className="login-feature-item">
              <span className="login-feature-icon">
                <ApartmentOutlined />
              </span>
              SVG + dagre 交互式血缘图
            </div>
            <div className="login-feature-item">
              <span className="login-feature-icon">
                <CloudUploadOutlined />
              </span>
              DDL 一键解析与批量导入导出
            </div>
          </div>
        </div>

        <div className="login-brand-footer"></div>
      </div>

      <div className="login-form-panel">
        <div className="login-card">
          <h2 className="login-card-title">登录工作台</h2>
          <p className="login-card-sub">使用平台账号进入元数据目录</p>

          <Form
            form={form}
            layout="vertical"
            onFinish={(vals: { username: string; password: string }) =>
              void doLogin(vals.username, vals.password)
            }
          >
            <Form.Item
              name="username"
              label="用户名"
              rules={[{ required: true, message: "请输入用户名" }]}
            >
              <Input
                size="large"
                prefix={<UserOutlined className="ui-muted" />}
                placeholder="admin"
              />
            </Form.Item>
            <Form.Item
              name="password"
              label="密码"
              rules={[{ required: true, message: "请输入密码" }]}
            >
              <Input.Password
                size="large"
                prefix={<LockOutlined className="ui-muted" />}
                placeholder="请输入密码"
              />
            </Form.Item>
            <Button type="primary" htmlType="submit" size="large" block loading={submitting}>
              登录
            </Button>
          </Form>

          <div className="login-demo-box">
            <div className="login-demo-title">快速体验演示账号</div>
            <div className="login-demo-buttons">
              <Button size="small" onClick={() => void doLogin("admin", "admin123")}>
                管理员
              </Button>
              <Button size="small" onClick={() => void doLogin("steward", "steward123")}>
                数据管家
              </Button>
              <Button size="small" onClick={() => void doLogin("viewer", "viewer123")}>
                只读访客
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
