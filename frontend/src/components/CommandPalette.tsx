import { useEffect, useRef, useState } from "react";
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
  const [keyword, setKeyword] = useState("");
  const [loading, setLoading] = useState(false);
  const [items, setItems] = useState<QuickSearchItem[]>([]);
  const inputRef = useRef<InputRef>(null);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      inputRef.current?.focus({ preventScroll: true });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    const timer = window.setTimeout(() => {
      quickSearch(keyword)
        .then((res) => {
          if (active) setItems(res);
        })
        .catch(() => {
          if (active) setItems([]);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [open, keyword]);

  const handleSelect = (item: QuickSearchItem) => {
    setOpen(false);
    setKeyword("");
    navigate(item.path);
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
      <div className="cmd-modal-input">
        <Input
          ref={inputRef}
          size="large"
          prefix={<SearchOutlined className="ui-muted" />}
          placeholder="搜索表名、字段、标签、业务术语或血缘任务..."
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onPressEnter={() => {
            if (items.length > 0) {
              handleSelect(items[0]);
            } else {
              setOpen(false);
              navigate(`/search?keyword=${encodeURIComponent(keyword)}`);
            }
          }}
          allowClear
        />
      </div>
      <div className="cmd-results">
        {loading ? (
          <div style={{ textAlign: "center", padding: 32 }}>
            <Spin />
          </div>
        ) : items.length === 0 ? (
          <div className="page-empty-box" style={{ padding: 28 }}>
            未找到匹配资产，按回车前往全局搜索页
          </div>
        ) : (
          items.map((item) => (
            <div
              key={`${item.entity_type}:${item.entity_id}`}
              className="cmd-result-item"
              onClick={() => handleSelect(item)}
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
    </Modal>
  );
}
