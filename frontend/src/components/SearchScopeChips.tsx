import { SEARCH_SCOPES } from "../utils/searchScope";

interface SearchScopeChipsProps {
  /** 当前生效的实体类型；空字符串表示「全部」 */
  activeType: string;
  onSelect: (entityType: string) => void;
}

/** 搜索类型限定芯片：命令面板与全局搜索页共用，保证「表 / 字段 / 术语…」选项一致。 */
export function SearchScopeChips({ activeType, onSelect }: SearchScopeChipsProps) {
  return (
    <div className="search-scope-chips">
      <button
        type="button"
        className={`search-scope-chip ${!activeType ? "search-scope-chip-active" : ""}`}
        onClick={() => onSelect("")}
      >
        全部
      </button>
      {SEARCH_SCOPES.map((item) => (
        <button
          key={item.entityType}
          type="button"
          className={`search-scope-chip ${
            activeType === item.entityType ? "search-scope-chip-active" : ""
          }`}
          onClick={() => onSelect(item.entityType)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}
