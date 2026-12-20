import { formatDiffValue } from "../utils/format";

interface ChangeItem {
  field: string;
  label: string;
  before: unknown;
  after: unknown;
}

interface AuditChangeListProps {
  changes?: ChangeItem[] | null;
}

export function AuditChangeList({ changes }: AuditChangeListProps) {
  if (!changes || changes.length === 0) {
    return <span className="ui-muted">无字段级变更明细</span>;
  }
  return (
    <div className="audit-diff-list">
      {changes.map((c) => (
        <div className="audit-diff-row" key={c.field}>
          <div className="audit-diff-field">{c.label || c.field}</div>
          <div className="audit-diff-before">{formatDiffValue(c.before)}</div>
          <div className="audit-diff-after">{formatDiffValue(c.after)}</div>
        </div>
      ))}
    </div>
  );
}
