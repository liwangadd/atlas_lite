import { Tooltip } from "antd";
import { CloseOutlined, BranchesOutlined, StopOutlined } from "@ant-design/icons";

interface TagBadgeProps {
  name: string;
  color?: string;
  source?: string;
  blocked?: boolean;
  path?: string[];
  blockReason?: string | null;
  closable?: boolean;
  onClose?: () => void;
  onClick?: () => void;
}

const VALID_COLORS = new Set([
  "blue",
  "red",
  "orange",
  "green",
  "purple",
  "indigo",
  "cyan",
  "slate",
]);

export function TagBadge({
  name,
  color = "blue",
  source = "direct",
  blocked = false,
  path,
  blockReason,
  closable = false,
  onClose,
  onClick,
}: TagBadgeProps) {
  const safeColor = VALID_COLORS.has(color) ? color : "slate";
  const classes = [
    "atlas-tag-badge",
    `atlas-tag-badge-${safeColor}`,
    source === "propagated" ? "atlas-tag-propagated" : "",
    blocked ? "atlas-tag-blocked" : "",
  ]
    .filter(Boolean)
    .join(" ");

  const tip = blocked
    ? `已屏蔽传播${blockReason ? `：${blockReason}` : ""}`
    : source === "propagated"
      ? `传播标签 · 路径：${path && path.length > 0 ? path.join(" → ") : "上游血缘/父表"}`
      : "直接挂载标签";

  return (
    <Tooltip title={tip}>
      <span
        className={classes}
        onClick={onClick}
        role={onClick ? "button" : undefined}
        tabIndex={onClick ? 0 : undefined}
        onKeyDown={
          onClick
            ? (e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onClick();
                }
              }
            : undefined
        }
        style={onClick ? { cursor: "pointer" } : undefined}
      >
        {blocked ? (
          <StopOutlined className="atlas-tag-icon" />
        ) : source === "propagated" ? (
          <BranchesOutlined className="atlas-tag-icon" />
        ) : null}
        <span>{name}</span>
        {closable && onClose ? (
          <CloseOutlined
            className="atlas-tag-close"
            onClick={(e) => {
              e.stopPropagation();
              onClose();
            }}
          />
        ) : null}
      </span>
    </Tooltip>
  );
}
