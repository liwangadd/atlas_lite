import {
  BookOutlined,
  BranchesOutlined,
  ColumnWidthOutlined,
  DatabaseOutlined,
  TableOutlined,
  TagsOutlined,
} from "@ant-design/icons";

interface EntityTypeIconProps {
  entityType: string;
  /** 未知实体类型的兜底图标：命令面板沿用血缘任务图标，收藏页沿用数据库图标。 */
  fallback?: "process" | "database";
}

/** 统一实体类型图标映射，避免命令面板与收藏页各维护一份 switch。 */
export function EntityTypeIcon({ entityType, fallback = "process" }: EntityTypeIconProps) {
  switch (entityType) {
    case "table":
      return <TableOutlined />;
    case "column":
      return <ColumnWidthOutlined />;
    case "classification":
      return <TagsOutlined />;
    case "glossary_term":
      return <BookOutlined />;
    case "process":
      return <BranchesOutlined />;
    default:
      return fallback === "database" ? <DatabaseOutlined /> : <BranchesOutlined />;
  }
}
