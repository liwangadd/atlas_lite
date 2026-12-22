/* 实体详情路由映射：纯函数集中维护，避免各页面重复拼接路径。 */

/**
 * 将实体映射到前端详情路由。
 * column 借助所属 table_id 跳转到表详情并携带 column_id 供详情页定位闪烁字段行；process 无独立页面，借助关联表 table_id 跳转表详情血缘模块，缺省回资产目录。
 */
export function buildEntityPath(
  entityType: string,
  entityId: number,
  tableId?: number | null,
): string {
  switch (entityType) {
    case "table":
      return `/tables/${entityId}`;
    case "column":
      return tableId ? `/tables/${tableId}?column_id=${entityId}` : "/catalog";
    case "classification":
      return `/classifications?id=${entityId}`;
    case "glossary_term":
      return `/glossary?term_id=${entityId}`;
    case "process":
      return tableId ? `/tables/${tableId}?tab=lineage` : "/catalog";
    default:
      return "/catalog";
  }
}
