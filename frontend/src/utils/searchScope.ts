/* 全局搜索类型限定（参考 Alfred 关键字前缀）：
 * 在搜索框输入「类型关键字 + 空格或冒号 + 查询词」即可只搜索指定实体类型，
 * 例如「表 订单」「table:订单」「字段 手机号」「术语 活跃用户」。
 * 命令面板（Cmd/Ctrl+K）与全局搜索页共用本解析器，保证两端语义一致。
 * 类型取值与 ENTITY_TYPES、docs/llm/contracts.md 保持同步。 */

import { ENTITY_TYPE_LABELS } from "./metaOptions";

export type SearchScopeEntityType =
  "table" | "column" | "glossary_term" | "classification" | "process";

export interface SearchScope {
  entityType: SearchScopeEntityType;
  /** 中文展示名，取 ENTITY_TYPE_LABELS 同名标签 */
  label: string;
  /** 英文规范前缀，用于 Tab 补全后写入输入框 */
  keyword: string;
  /** 可识别的全部别名（英文全称/缩写/中文），大小写不敏感 */
  aliases: string[];
  /** 输入示例，用于类型提示 */
  example: string;
}

export const SEARCH_SCOPES: SearchScope[] = [
  {
    entityType: "table",
    label: ENTITY_TYPE_LABELS.table,
    keyword: "table",
    aliases: ["table", "tbl", "t", "表", "数据表"],
    example: "表 订单",
  },
  {
    entityType: "column",
    label: ENTITY_TYPE_LABELS.column,
    keyword: "column",
    aliases: ["column", "col", "c", "字段", "列"],
    example: "字段 手机号",
  },
  {
    entityType: "glossary_term",
    label: ENTITY_TYPE_LABELS.glossary_term,
    keyword: "term",
    aliases: ["term", "glossary", "g", "术语", "业务术语"],
    example: "术语 活跃用户",
  },
  {
    entityType: "classification",
    label: ENTITY_TYPE_LABELS.classification,
    keyword: "tag",
    aliases: ["tag", "cls", "classification", "标签", "分类标签"],
    example: "标签 敏感",
  },
  {
    entityType: "process",
    label: ENTITY_TYPE_LABELS.process,
    keyword: "process",
    aliases: ["process", "job", "p", "任务", "血缘任务"],
    example: "任务 etl",
  },
];

export interface ParsedSearchInput {
  /** 是否识别到类型前缀（前缀后必须跟随空格或冒号） */
  triggered: boolean;
  /** 生效的实体类型；未识别到前缀时为空字符串 */
  entityType: string;
  /** 去掉类型前缀后的检索关键词 */
  keyword: string;
}

export interface ScopeCompletion {
  entityType: SearchScopeEntityType;
  /** 补全后应写入输入框的前缀关键字 */
  keyword: string;
}

const SEPARATED_RE = /^([^\s:：]+)(?:\s*[:：]\s*|\s+)([\s\S]*)$/;

function findScopeByAlias(token: string): SearchScope | undefined {
  const normalized = token.trim().toLowerCase();
  if (!normalized) return undefined;
  return SEARCH_SCOPES.find((scope) => scope.aliases.includes(normalized));
}

export function parseSearchInput(raw: string): ParsedSearchInput {
  const match = SEPARATED_RE.exec(raw);
  if (match) {
    const scope = findScopeByAlias(match[1]);
    if (scope) {
      return { triggered: true, entityType: scope.entityType, keyword: match[2].trim() };
    }
  }
  return { triggered: false, entityType: "", keyword: raw.trim() };
}

export function getSearchScope(entityType: string): SearchScope | undefined {
  return SEARCH_SCOPES.find((scope) => scope.entityType === entityType);
}

/** Tab 补全：仅在当前输入只是未完成的类型前缀时返回补全结果；有歧义或已带查询词时返回 null。 */
export function completeScopeKeyword(raw: string): ScopeCompletion | null {
  const trimmed = raw.trim();
  if (!trimmed || /\s/.test(trimmed) || /[:：]/.test(trimmed)) return null;
  const typed = trimmed.toLowerCase();
  const isAscii = /^[a-z]+$/.test(typed);

  // 精确别名优先：t → table、g → term、表 → 表
  const exact = findScopeByAlias(typed);
  if (exact) {
    return { entityType: exact.entityType, keyword: isAscii ? exact.keyword : typed };
  }

  // 前缀匹配：候选必须全部落在同一类型，避免 ta / cl 这类歧义
  const matchedScopes = SEARCH_SCOPES.filter((scope) =>
    scope.aliases.some((alias) => alias.startsWith(typed)),
  );
  if (matchedScopes.length !== 1) return null;
  const scope = matchedScopes[0];
  const alias = scope.aliases.find((item) => item.startsWith(typed));
  if (!alias) return null;
  return { entityType: scope.entityType, keyword: alias };
}
