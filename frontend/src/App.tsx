import { Suspense, lazy } from "react";
import { Location, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { CommandPaletteProvider } from "./app/CommandPaletteContext";
import { useAuth } from "./app/authContextValue";
import { AppShell } from "./components/AppShell";
import { PageLoading } from "./components/Loading";

// 路由级懒加载：首屏只加载当前路由对应页面的 chunk
const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
const CatalogPage = lazy(() =>
  import("./pages/CatalogPage").then((m) => ({ default: m.CatalogPage })),
);
const TableDetailPage = lazy(() =>
  import("./pages/TableDetailPage").then((m) => ({ default: m.TableDetailPage })),
);
const SearchPage = lazy(() =>
  import("./pages/SearchPage").then((m) => ({ default: m.SearchPage })),
);
const LineagePage = lazy(() =>
  import("./pages/LineagePage").then((m) => ({ default: m.LineagePage })),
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
const LoginPage = lazy(() => import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })));

function ProtectedLayout() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <PageLoading />;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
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

function LoginRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <PageLoading />;
  if (user) {
    const from = (location.state as { from?: Location } | null)?.from;
    const target = from ? `${from.pathname}${from.search}` : "/";
    return <Navigate to={target} replace />;
  }
  return (
    <Suspense fallback={<PageLoading />}>
      <LoginPage />
    </Suspense>
  );
}

export function App() {
  return (
    <CommandPaletteProvider>
      <Routes>
        <Route path="/login" element={<LoginRoute />} />
        <Route element={<ProtectedLayout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/catalog" element={<CatalogPage />} />
          <Route path="/tables/:id" element={<TableDetailPage />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/lineage" element={<LineagePage />} />
          <Route path="/classifications" element={<ClassificationPage />} />
          <Route path="/glossary" element={<GlossaryPage />} />
          <Route path="/ingestion" element={<IngestionPage />} />
          <Route path="/favorites" element={<FavoritesPage />} />
          <Route path="/audit" element={<AuditPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </CommandPaletteProvider>
  );
}
