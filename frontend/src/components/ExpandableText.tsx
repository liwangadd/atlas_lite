import { useEffect, useRef, useState } from "react";

interface ExpandableTextProps {
  text?: string | null;
  emptyText?: string;
  className?: string;
  prefix?: string;
}

/** 长文本默认折叠为两行，可点击展开查看全文；未溢出时不显示切换按钮。 */
export function ExpandableText({ text, emptyText = "—", className, prefix }: ExpandableTextProps) {
  const content = (text || "").trim();
  const [expanded, setExpanded] = useState(false);
  const [overflowing, setOverflowing] = useState(false);
  const bodyRef = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    setExpanded(false);
  }, [content]);

  useEffect(() => {
    if (!content) {
      setOverflowing(false);
      return;
    }
    if (expanded) return;
    const el = bodyRef.current;
    if (!el) return;
    setOverflowing(el.scrollHeight > el.clientHeight + 1);
  }, [content, expanded]);

  if (!content) {
    return <span className="ui-muted">{emptyText}</span>;
  }

  return (
    <div className={`expandable-text${className ? ` ${className}` : ""}`}>
      <span
        ref={bodyRef}
        className={`expandable-text-body ${
          expanded ? "expandable-text-body-expanded" : "expandable-text-body-clamped"
        }`}
        title={expanded ? undefined : content}
      >
        {prefix ? <b>{prefix}</b> : null}
        {content}
      </span>
      {overflowing ? (
        <button
          type="button"
          className="expandable-text-toggle"
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? "收起" : "展开"}
        </button>
      ) : null}
    </div>
  );
}
