import { useEffect, useState } from "react";
import { Button } from "antd";
import {
  ArrowRightOutlined,
  CloudUploadOutlined,
  DatabaseOutlined,
  ReloadOutlined,
  SearchOutlined,
} from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { fetchDashboardStats } from "../api/catalog";
import { DashboardStatsRead } from "../api/types";
import { useCommandPalette } from "../app/commandPaletteValue";
import { PageLoading } from "../components/Loading";
import { PageHeader } from "../components/PageHeader";
import { TagBadge } from "../components/TagBadge";
import { useMessageApi } from "../hooks/useMessageApi";
import { getErrorMessage } from "../utils/error";
import { formatDateTime } from "../utils/format";
import { AUDIT_ACTION_LABELS, DATA_SOURCE_LABELS } from "../utils/metaOptions";

export function DashboardPage() {
  const [stats, setStats] = useState<DashboardStatsRead | null>(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const { setOpen } = useCommandPalette();
  const msg = useMessageApi();

  const load = async () => {
    setLoading(true);
    try {
      setStats(await fetchDashboardStats());
    } catch (err) {
      msg.error(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading && !stats) return <PageLoading />;

  const tableTotal = stats?.table_count || 0;
  const tagPct = tableTotal ? Math.round(((stats?.tagged_table_count || 0) / tableTotal) * 100) : 0;
  const descPct = tableTotal
    ? Math.round(((stats?.described_table_count || 0) / tableTotal) * 100)
    : 0;
  const maxSrcCnt = Math.max(1, ...(stats?.source_type_distribution || []).map((x) => x.count));

  return (
    <div className="page-shell">
      <PageHeader
        title="概览工作台"
        subtitle="全局资产规模、治理覆盖度与最近元数据变更动态"
        extra={
          <>
            <Button icon={<SearchOutlined />} onClick={() => setOpen(true)}>
              快速搜索 (⌘K)
            </Button>
            <Button icon={<CloudUploadOutlined />} onClick={() => navigate("/ingestion")}>
              DDL 导入
            </Button>
            <Button type="primary" icon={<ReloadOutlined />} onClick={() => void load()}>
              刷新
            </Button>
          </>
        }
      />

      <div className="dash-kpi-grid">
        <div className="dash-kpi-card">
          <div className="dash-kpi-label">数据源 / 数据库</div>
          <div className="dash-kpi-value">
            {stats?.data_source_count ?? 0}
            <span className="ui-muted" style={{ fontSize: 16, fontWeight: 400, marginLeft: 6 }}>
              / {stats?.database_count ?? 0} 库
            </span>
          </div>
          <div className="dash-kpi-foot">覆盖多源异构实例</div>
        </div>

        <div className="dash-kpi-card">
          <div className="dash-kpi-label">数据表</div>
          <div className="dash-kpi-value">{stats?.table_count ?? 0}</div>
          <div className="dash-kpi-foot">含物理表、视图与外部表</div>
        </div>

        <div className="dash-kpi-card">
          <div className="dash-kpi-label">标签覆盖率</div>
          <div className="dash-kpi-value">{tagPct}%</div>
          <div className="dash-kpi-foot">
            已打标 {stats?.tagged_table_count ?? 0} / {tableTotal} 表（含传播）
          </div>
        </div>

        <div className="dash-kpi-card">
          <div className="dash-kpi-label">描述完善度</div>
          <div className="dash-kpi-value">{descPct}%</div>
          <div className="dash-kpi-foot">
            血缘任务 {stats?.lineage_process_count ?? 0} · 术语 {stats?.glossary_term_count ?? 0}
          </div>
        </div>
      </div>

      <div className="dash-quick-grid">
        <button type="button" className="dash-quick-btn" onClick={() => navigate("/catalog")}>
          <div className="dash-quick-title">浏览资产目录</div>
          <div className="dash-quick-sub">按数据源 / 库树查看与编辑表结构</div>
        </button>
        <button type="button" className="dash-quick-btn" onClick={() => navigate("/lineage")}>
          <div className="dash-quick-title">探索数据血缘</div>
          <div className="dash-quick-sub">交互式 DAG 查看上下游影响面</div>
        </button>
        <button
          type="button"
          className="dash-quick-btn"
          onClick={() => navigate("/classifications")}
        >
          <div className="dash-quick-title">管理分类标签</div>
          <div className="dash-quick-sub">分级打标与双通道自动传播</div>
        </button>
        <button type="button" className="dash-quick-btn" onClick={() => navigate("/glossary")}>
          <div className="dash-quick-title">维护业务术语</div>
          <div className="dash-quick-sub">统一指标口径并关联表字段</div>
        </button>
      </div>

      <div className="dash-main-grid">
        <div className="ui-card">
          <div className="ui-card-header">
            <h2 className="ui-card-title">最近变更审计</h2>
            <Button type="link" size="small" onClick={() => navigate("/audit")}>
              查看全部 <ArrowRightOutlined />
            </Button>
          </div>
          <div className="ui-card-pad">
            {(stats?.recent_audits || []).length === 0 ? (
              <div className="ui-muted">暂无变更记录</div>
            ) : (
              stats?.recent_audits.map((a) => (
                <div className="dash-audit-item" key={a.id}>
                  <div>
                    <div className="dash-audit-summary">{a.summary || a.entity_label}</div>
                    <div className="dash-audit-meta">
                      @{a.actor_name} · {AUDIT_ACTION_LABELS[a.action] || a.action} ·{" "}
                      {formatDateTime(a.created_at)}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="ui-card">
          <div className="ui-card-header">
            <h2 className="ui-card-title">数据源分布与热门标签</h2>
          </div>
          <div className="ui-card-pad dash-progress-row">
            {(stats?.source_type_distribution || []).map((row) => (
              <div key={row.source_type}>
                <div className="dash-bar-meta">
                  <span>{DATA_SOURCE_LABELS[row.source_type] || row.source_type}</span>
                  <span>{row.count} 表</span>
                </div>
                <div className="dash-bar-track">
                  <div
                    className="dash-bar-fill"
                    style={{ width: `${Math.round((row.count / maxSrcCnt) * 100)}%` }}
                  />
                </div>
              </div>
            ))}

            <div style={{ paddingTop: 12, borderTop: "1px solid var(--ui-border)" }}>
              <div className="dash-kpi-label" style={{ marginBottom: 8 }}>
                高频分类标签
              </div>
              <div className="ui-tag-flow">
                {(stats?.top_tags || []).map((tg) => (
                  <TagBadge
                    key={tg.name}
                    name={`${tg.name} (${tg.count})`}
                    color={tg.color}
                    onClick={() => navigate("/classifications")}
                  />
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {stats && stats.favorite_tables.length > 0 ? (
        <div className="ui-card">
          <div className="ui-card-header">
            <h2 className="ui-card-title">
              <DatabaseOutlined style={{ marginRight: 6 }} />
              我的收藏表
            </h2>
            <Button type="link" size="small" onClick={() => navigate("/favorites")}>
              管理收藏 <ArrowRightOutlined />
            </Button>
          </div>
          <div className="ui-card-pad fav-grid">
            {stats.favorite_tables.map((t) => (
              <div className="fav-card" key={t.id}>
                <div>
                  <div className="fav-card-title" onClick={() => navigate(`/tables/${t.id}`)}>
                    {t.name}
                  </div>
                  <div className="catalog-table-sub">
                    {t.data_source_name} / {t.database_name}
                  </div>
                  <div style={{ marginTop: 8 }} className="ui-tag-flow">
                    {t.tags.slice(0, 3).map((tg) => (
                      <TagBadge
                        key={`${tg.classification_id}-${tg.source}-${tg.source_entity_id}`}
                        name={tg.classification_name}
                        color={tg.color}
                        source={tg.source}
                      />
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
