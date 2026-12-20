import React from "react";
import ReactDOM from "react-dom/client";
import { ConfigProvider } from "antd";
import zhCN from "antd/lib/locale/zh_CN";
import moment from "moment";
import "moment/locale/zh-cn";
import { BrowserRouter } from "react-router-dom";

// 样式层叠顺序不可调换：antd 官方 CSS → 令牌 → 基础 → 骨架 → 通用原语 →
// 各页面样式 → antd v4 覆写层（必须最后，才能压住前面同名规则）。
import "antd/dist/antd.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/ui-kit.css";
import "./styles/components/entity-modal.css";
import "./styles/pages/catalog.css";
import "./styles/pages/login.css";
import "./styles/pages/modules.css";
import "./styles/pages/search.css";
import "./styles/pages/favorites.css";
import "./styles/pages/table-detail.css";
import "./styles/antd-v4-overrides.css";

import { App } from "./App";
import { AuthProvider } from "./app/AuthContext";

moment.locale("zh-cn");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ConfigProvider locale={zhCN}>
      <AuthProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </AuthProvider>
    </ConfigProvider>
  </React.StrictMode>,
);
