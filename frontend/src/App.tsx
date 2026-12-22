import { Suspense, lazy } from "react";
import { Result } from "antd";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { CommandPaletteProvider } from "./app/CommandPaletteContext";
import { useAccess } from "./app/accessContextValue";
import { AppShell } from "./components/AppShell";
import { PageLoading } from "./components/Loading";

// 路由级懒加载：首屏只加载当前路由对应页面的 chunk
const CatalogPage = lazy(() =>
  import("./pages/CatalogPage").then((m) => ({ default: m.CatalogPage })),
);
const TableDetailPage = lazy(() =>
  import("./pages/TableDetailPage").then((m) => ({ default: m.TableDetailPage })),
);
const SearchPage = lazy(() =>
  import("./pages/SearchPage").then((m) => ({ default: m.SearchPage })),
);
const ClassificationPage = lazy(() =>
  import("./pages/ClassificationPage").then((m) => ({ default: m.ClassificationPage })),
);
const GlossaryPage = lazy(() =>
  import("./pages/GlossaryPage").then((m) => ({ default: m.GlossaryPage })),
);
const IngestionPage = lazy(() =>
  import("./pages/IngestionPage").then((m) => ({ default: m.IngestionPage })),
);
const FavoritesPage = lazy(() =>
  import("./pages/FavoritesPage").then((m) => ({ default: m.FavoritesPage })),
);
const AuditPage = lazy(() => import("./pages/AuditPage").then((m) => ({ default: m.AuditPage })));
const AccessPage = lazy(() =>
  import("./pages/AccessPage").then((m) => ({ default: m.AccessPage })),
);

function NoAccessScreen() {
  return (
    <div className="page-shell">
      <div className="ui-card">
        <Result
          status="403"
          title="当前 IP 未绑定访问角色"
          subTitle="请联系管理员在「IP 访问控制」中为本机来源 IP 绑定 admin、meta_mgr 或 meta_reader 角色后刷新页面。"
        />
      </div>
    </div>
  );
}

function ProtectedLayout() {
  const { access, loading } = useAccess();
  if (loading) return <PageLoading />;
  if (!access) return <NoAccessScreen />;
  return (
    <AppShell>
      {/* Suspense 必须放在 AppShell 内部：懒加载页面首次进入只替换内容区，
          否则外层 Suspense 会把侧边栏/顶栏一起挂起隐藏，看起来像整页刷新。 */}
      <Suspense fallback={<PageLoading />}>
        <Outlet />
      </Suspense>
    </AppShell>
  );
}

export function App() {
  return (
    <CommandPaletteProvider>
      <Routes>
        <Route element={<ProtectedLayout />}>
          <Route path="/" element={<Navigate to="/catalog" replace />} />
          <Route path="/catalog" element={<CatalogPage />} />
          <Route path="/tables/:id" element={<TableDetailPage />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/classifications" element={<ClassificationPage />} />
          <Route path="/glossary" element={<GlossaryPage />} />
          <Route path="/ingestion" element={<IngestionPage />} />
          <Route path="/favorites" element={<FavoritesPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/access" element={<AccessPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/catalog" replace />} />
      </Routes>
    </CommandPaletteProvider>
  );
}
