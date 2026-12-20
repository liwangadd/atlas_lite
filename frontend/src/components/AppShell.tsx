import { ReactNode, useState } from "react";
import { Avatar, Button, Dropdown, Menu, Tag } from "antd";
import {
  AuditOutlined,
  BookOutlined,
  BranchesOutlined,
  CloudUploadOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  SearchOutlined,
  StarOutlined,
  TagsOutlined,
} from "@ant-design/icons";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../app/authContextValue";
import { useCommandPalette } from "../app/commandPaletteValue";
import { ROLE_LABELS } from "../utils/metaOptions";
import { CommandPalette } from "./CommandPalette";

interface AppShellProps {
  children: ReactNode;
}

const NAV_GROUPS = [
  {
    label: "发现与探索",
    items: [
      { path: "/", label: "概览工作台", icon: <DashboardOutlined /> },
      { path: "/catalog", label: "资产目录", icon: <DatabaseOutlined /> },
      { path: "/search", label: "全局搜索", icon: <SearchOutlined /> },
      { path: "/lineage", label: "数据血缘", icon: <BranchesOutlined /> },
    ],
  },
  {
    label: "治理与语义",
    items: [
      { path: "/classifications", label: "分类标签", icon: <TagsOutlined /> },
      { path: "/glossary", label: "业务术语表", icon: <BookOutlined /> },
      { path: "/ingestion", label: "导入与导出", icon: <CloudUploadOutlined /> },
    ],
  },
  {
    label: "个人与合规",
    items: [
      { path: "/favorites", label: "收藏与搜索", icon: <StarOutlined /> },
      { path: "/audit", label: "变更审计", icon: <AuditOutlined /> },
    ],
  },
];

export function AppShell({ children }: AppShellProps) {
  const [collapsed, setCollapsed] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const { setOpen } = useCommandPalette();

  const isActive = (path: string) => {
    if (path === "/") return location.pathname === "/";
    if (path === "/catalog" && location.pathname.startsWith("/tables/")) return true;
    return location.pathname.startsWith(path);
  };

  const userMenu = (
    <Menu>
      <Menu.Item key="role" disabled>
        角色：{ROLE_LABELS[user?.role || "viewer"] || user?.role}
      </Menu.Item>
      <Menu.Divider />
      <Menu.Item key="logout" icon={<LogoutOutlined />} onClick={logout}>
        退出登录
      </Menu.Item>
    </Menu>
  );

  return (
    <div className="app-shell">
      <aside className={`app-sider ${collapsed ? "app-sider-collapsed" : ""}`}>
        <div className="app-brand" onClick={() => navigate("/")}>
          <div className="app-brand-mark">A</div>
          {!collapsed ? (
            <div className="app-brand-text">
              <span className="app-brand-title">Atlas Lite</span>
              <span className="app-brand-sub">数据库元数据目录</span>
            </div>
          ) : null}
        </div>

        <nav className="app-sider-nav">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} style={{ marginBottom: 12 }}>
              {!collapsed ? <div className="app-nav-group-label">{group.label}</div> : null}
              {group.items.map((item) => (
                <button
                  key={item.path}
                  type="button"
                  className={`app-nav-item ${isActive(item.path) ? "app-nav-item-active" : ""}`}
                  onClick={() => navigate(item.path)}
                  title={collapsed ? item.label : undefined}
                >
                  <span className="app-nav-icon">{item.icon}</span>
                  {!collapsed ? <span className="app-nav-label">{item.label}</span> : null}
                </button>
              ))}
            </div>
          ))}
        </nav>

        <div className="app-sider-footer">
          {!collapsed ? (
            <span className="ui-muted" style={{ fontSize: 11 }}>
              v0.1.0
            </span>
          ) : null}
          <Button
            type="text"
            size="small"
            icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            onClick={() => setCollapsed((c) => !c)}
          />
        </div>
      </aside>

      <div className={`app-main ${collapsed ? "app-main-collapsed" : ""}`}>
        <header className="app-topbar">
          <div className="app-topbar-left">
            <button type="button" className="app-cmd-trigger" onClick={() => setOpen(true)}>
              <span className="app-cmd-trigger-left">
                <SearchOutlined className="app-cmd-trigger-icon" />
                <span>快速搜索表、字段、标签或术语...</span>
              </span>
              <span className="app-kbd">⌘ K</span>
            </button>
          </div>

          <div className="app-topbar-right">
            <Tag color="blue">{ROLE_LABELS[user?.role || "viewer"] || user?.role}</Tag>
            <Dropdown overlay={userMenu} trigger={["click"]}>
              <div className="app-user-chip">
                <Avatar size={30} style={{ backgroundColor: "var(--ui-brand-6)" }}>
                  {(user?.display_name || user?.username || "U").slice(0, 1)}
                </Avatar>
                <div className="app-user-meta">
                  <span className="app-user-name">{user?.display_name || user?.username}</span>
                  <span className="app-user-role">@{user?.username}</span>
                </div>
              </div>
            </Dropdown>
          </div>
        </header>

        <main className="app-content">{children}</main>
      </div>

      <CommandPalette />
    </div>
  );
}
