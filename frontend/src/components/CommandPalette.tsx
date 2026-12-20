import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Input, Modal, Spin } from "antd";
import type { InputRef } from "antd";
import {
  BookOutlined,
  BranchesOutlined,
  ColumnWidthOutlined,
  SearchOutlined,
  TableOutlined,
  TagsOutlined,
} from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { quickSearch } from "../api/search";
import { QuickSearchItem } from "../api/types";
import { useCommandPalette } from "../app/commandPaletteValue";
import { ENTITY_TYPE_LABELS } from "../utils/metaOptions";
import {
  SEARCH_SCOPES,
  completeScopeKeyword,
  getSearchScope,
  parseSearchInput,
} from "../utils/searchScope";

function renderIcon(type: string) {
  switch (type) {
    case "table":
      return <TableOutlined />;
    case "column":
      return <ColumnWidthOutlined />;
    case "classification":
      return <TagsOutlined />;
    case "glossary_term":
      return <BookOutlined />;
    default:
      return <BranchesOutlined />;
  }
}

export function CommandPalette() {
  const { open, setOpen } = useCommandPalette();
  const navigate = useNavigate();
  const [input, setInput] = useState("");
  const [scope, setScope] = useState("");
  const [loading, setLoading] = useState(false);
  const [items, setItems] = useState<QuickSearchItem[]>([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<InputRef>(null);
  const resultsRef = useRef<HTMLDivElement>(null);

  // 输入框里带类型前缀（如「表 订单」）时前缀优先，否则使用下方类型芯片选择
  const parsed = useMemo(() => parseSearchInput(input), [input]);
  const effectiveType = parsed.triggered ? parsed.entityType : scope;
  const effectiveKeyword = parsed.triggered ? parsed.keyword : input.trim();
  const activeScope = getSearchScope(effectiveType);
  const hasSearchQuery = Boolean(effectiveKeyword || effectiveType);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      inputRef.current?.focus({ preventScroll: true });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [open]);

  // 关闭时清空面板会话状态：再次打开保持空白初始态，不沿用旧关键词，也不自动发起请求
  useEffect(() => {
    if (open) return;
    setInput("");
    setScope("");
    setLoading(false);
    setItems([]);
    setActiveIndex(0);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    // 打开面板（无关键词且未选类型）不请求后端，仅用户输入或选择类型芯片后才检索
    if (!hasSearchQuery) {
      setLoading(false);
      setItems([]);
      setActiveIndex(0);
      return;
    }
    let active = true;
    setLoading(true);
    const timer = window.setTimeout(() => {
      quickSearch(effectiveKeyword, effectiveType || undefined)
        .then((res) => {
          if (!active) return;
          setItems(res);
          setActiveIndex(0);
        })
        .catch(() => {
          if (!active) return;
          setItems([]);
          setActiveIndex(0);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [open, hasSearchQuery, effectiveKeyword, effectiveType]);

  // Esc 在面板刚打开、焦点尚未进入输入框时也要能关闭（不依赖 antd Modal 的焦点陷阱）
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [open, setOpen]);

  // 方向键切换后把当前项滚进可视区，避免高亮停留在滚动区外
  useEffect(() => {
    if (!open || items.length === 0) return;
    const node = resultsRef.current?.children[activeIndex];
    if (node instanceof HTMLElement) node.scrollIntoView({ block: "nearest" });
  }, [open, activeIndex, items]);

  const resetAndClose = () => {
    setOpen(false);
    setInput("");
    setScope("");
  };

  const handleSelect = (item: QuickSearchItem) => {
    resetAndClose();
    navigate(item.path);
  };

  const handleGoFullSearch = () => {
    const params = new URLSearchParams();
    if (effectiveKeyword) params.set("keyword", effectiveKeyword);
    if (effectiveType) params.set("entity_type", effectiveType);
    resetAndClose();
    const qs = params.toString();
    navigate(qs ? `/search?${qs}` : "/search");
  };

  const handleScopeClick = (next: string) => {
    // 已输入前缀时点击芯片：把前缀从输入框移除，保留查询词并把类型落到芯片状态
    if (parsed.triggered) {
      setInput(parsed.keyword);
    }
    setScope(next);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Tab" && !parsed.triggered) {
      const completion = completeScopeKeyword(input);
      if (completion) {
        e.preventDefault();
        setInput(`${completion.keyword} `);
      }
    }
  };

  // 方向键监听挂在面板层：焦点在输入框、类型芯片或结果项上时都能切换选中项
  const handlePanelKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (items.length === 0) return;
      e.preventDefault();
      const delta = e.key === "ArrowDown" ? 1 : -1;
      setActiveIndex((idx) => (idx + delta + items.length) % items.length);
      // 焦点在芯片或结果项上时交还输入框，保证随后回车能打开当前项
      if (document.activeElement !== inputRef.current?.input) {
        inputRef.current?.focus({ preventScroll: true });
      }
      return;
    }
    if (e.key === "Enter" && e.target === inputRef.current?.input) {
      if (items.length > 0) {
        handleSelect(items[Math.min(activeIndex, items.length - 1)]);
      } else {
        handleGoFullSearch();
      }
    }
  };

  return (
    <Modal
      visible={open}
      footer={null}
      closable={false}
      width={620}
      onCancel={() => setOpen(false)}
      bodyStyle={{ padding: 16 }}
      destroyOnClose
    >
      <div onKeyDown={handlePanelKeyDown}>
        <div className="cmd-modal-input">
          <Input
            ref={inputRef}
            size="large"
            prefix={<SearchOutlined className="ui-muted" />}
            placeholder="搜索，或输入「表 订单」「字段 手机号」限定类型..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            allowClear
          />
          <div className="cmd-scope-bar">
            <div className="search-scope-chips">
              <button
                type="button"
                className={`search-scope-chip ${!effectiveType ? "search-scope-chip-active" : ""}`}
                onClick={() => handleScopeClick("")}
              >
                全部
              </button>
              {SEARCH_SCOPES.map((item) => (
                <button
                  key={item.entityType}
                  type="button"
                  className={`search-scope-chip ${
                    effectiveType === item.entityType ? "search-scope-chip-active" : ""
                  }`}
                  onClick={() => handleScopeClick(item.entityType)}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <div className="search-scope-hint">
              {parsed.triggered && activeScope
                ? `已限定「${activeScope.label}」，仅搜索${activeScope.label}`
                : "输入「表 订单」「table:订单」「字段 手机号」等可限定类型，Tab 可补全前缀"}
            </div>
          </div>
        </div>
        <div className="cmd-results" ref={resultsRef}>
          {!hasSearchQuery ? (
            <div></div>
          ) : loading ? (
            <div style={{ textAlign: "center", padding: 32 }}>
              <Spin />
            </div>
          ) : items.length === 0 ? (
            <div className="page-empty-box" style={{ padding: 28 }}>
              {activeScope
                ? `未找到匹配的${activeScope.label}，按回车前往全局搜索页`
                : "未找到匹配资产，按回车前往全局搜索页"}
            </div>
          ) : (
            items.map((item, idx) => (
              <div
                key={`${item.entity_type}:${item.entity_id}`}
                className={`cmd-result-item ${idx === activeIndex ? "cmd-result-item-active" : ""}`}
                onClick={() => handleSelect(item)}
                onMouseEnter={() => setActiveIndex(idx)}
              >
                <div className="cmd-result-left">
                  <div className="cmd-result-icon">{renderIcon(item.entity_type)}</div>
                  <div>
                    <div className="cmd-result-title-row">
                      <span className="cmd-result-title">{item.title}</span>
                      {item.display_name ? (
                        <span className="cmd-result-cn">{item.display_name}</span>
                      ) : null}
                    </div>
                    <div className="cmd-result-sub">{item.subtitle}</div>
                  </div>
                </div>
                <span className="atlas-tag-badge atlas-tag-badge-slate">
                  {ENTITY_TYPE_LABELS[item.entity_type] || item.entity_type}
                </span>
              </div>
            ))
          )}
        </div>
        <div className="cmd-footer">
          <span className="cmd-footer-hint">↑↓ 选择 · Tab 补全类型 · Enter 打开 · Esc 关闭</span>
          <button type="button" className="cmd-footer-link" onClick={handleGoFullSearch}>
            查看全部结果
          </button>
        </div>
      </div>
    </Modal>
  );
}
