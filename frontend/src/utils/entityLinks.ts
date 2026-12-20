/* 实体详情路由映射：纯函数集中维护，避免各页面重复拼接路径。 */

/**
 * 将实体映射到前端详情路由。
 * column 借助所属 table_id 跳转到表详情；process 跳转血缘页；其余回资产目录。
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
      return tableId ? `/tables/${tableId}` : "/catalog";
    case "classification":
      return `/classifications?id=${entityId}`;
    case "glossary_term":
      return `/glossary?term_id=${entityId}`;
    case "process":
      return "/lineage";
    default:
      return "/catalog";
  }
}
