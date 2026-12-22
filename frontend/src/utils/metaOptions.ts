/* 跨端同步枚举与中文标签（与 backend/app/core/constants.py、docs/llm/contracts.md 同步） */

export const USER_ROLES = ["admin", "meta_mgr", "meta_reader"] as const;
export type UserRole = (typeof USER_ROLES)[number];

export const DATA_SOURCE_TYPES = [
  "mysql",
  "postgresql",
  "hive",
  "clickhouse",
  "oracle",
  "starrocks",
  "doris",
  "other",
] as const;

export const TABLE_TYPES = ["table", "view", "external", "materialized_view"] as const;

export const ENTITY_TYPES = [
  "data_source",
  "database",
  "table",
  "column",
  "process",
  "classification",
  "glossary_term",
] as const;

export const PROCESS_TYPES = ["sql", "spark", "flink", "etl", "bi", "manual"] as const;

export const LINEAGE_DIRECTIONS = ["input", "output"] as const;

export const AUDIT_ACTIONS = [
  "create",
  "update",
  "delete",
  "attach_tag",
  "detach_tag",
  "block_propagation",
  "unblock_propagation",
  "link_term",
  "unlink_term",
  "import_ddl",
  "import_batch",
] as const;

export const ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  meta_mgr: "元数据管理员",
  meta_reader: "元数据只读",
};

export const DATA_SOURCE_LABELS: Record<string, string> = {
  mysql: "MySQL",
  postgresql: "PostgreSQL",
  hive: "Hive",
  clickhouse: "ClickHouse",
  oracle: "Oracle",
  starrocks: "StarRocks",
  doris: "Doris",
  other: "其他",
};

export const TABLE_TYPE_LABELS: Record<string, string> = {
  table: "物理表",
  view: "视图",
  external: "外部表",
  materialized_view: "物化视图",
};

export const ENTITY_TYPE_LABELS: Record<string, string> = {
  data_source: "数据源",
  database: "数据库",
  table: "数据表",
  column: "字段",
  process: "血缘任务",
  classification: "分类标签",
  glossary_term: "业务术语",
};

export const PROCESS_TYPE_LABELS: Record<string, string> = {
  sql: "SQL",
  spark: "Spark",
  flink: "Flink",
  etl: "ETL 同步",
  bi: "BI 看板",
  manual: "手动维护",
};

export const AUDIT_ACTION_LABELS: Record<string, string> = {
  create: "新增",
  update: "更新",
  delete: "删除",
  attach_tag: "挂载标签",
  detach_tag: "移除标签",
  block_propagation: "屏蔽传播",
  unblock_propagation: "解除屏蔽",
  link_term: "关联术语",
  unlink_term: "解绑术语",
  import_ddl: "DDL 导入",
  import_batch: "批量导入",
};

export const TAG_COLOR_OPTIONS = [
  { value: "blue", label: "靛蓝" },
  { value: "red", label: "警示红" },
  { value: "orange", label: "琥珀橙" },
  { value: "green", label: "生态绿" },
  { value: "purple", label: "暮光紫" },
  { value: "indigo", label: "深靛" },
  { value: "cyan", label: "青蓝" },
  { value: "slate", label: "中性灰" },
];

/* 审计动作的语义色调（对应原型：新增/导入绿 · 更新蓝 · 标签紫 · 屏蔽橙 · 删除红）
 * 只收语义，颜色由 CSS tone 类决定，避免散落的 Tag color=。 */
export type ActionTone = "green" | "blue" | "purple" | "orange" | "red" | "slate";

export const AUDIT_ACTION_TONE: Record<string, ActionTone> = {
  create: "green",
  update: "blue",
  delete: "red",
  attach_tag: "purple",
  detach_tag: "purple",
  block_propagation: "orange",
  unblock_propagation: "orange",
  link_term: "blue",
  unlink_term: "blue",
  import_ddl: "green",
  import_batch: "green",
};

export function actionTone(action: string): ActionTone {
  return AUDIT_ACTION_TONE[action] || "slate";
}

export function toLabelOptions(labels: Record<string, string>) {
  return Object.entries(labels).map(([value, label]) => ({ value, label }));
}
