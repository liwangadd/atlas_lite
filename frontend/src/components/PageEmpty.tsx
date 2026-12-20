import { ReactNode } from "react";
import { InboxOutlined } from "@ant-design/icons";

interface PageEmptyProps {
  title: string;
  description?: string;
  icon?: ReactNode;
  extra?: ReactNode;
}

export function PageEmpty({ title, description, icon, extra }: PageEmptyProps) {
  return (
    <div className="page-empty-box">
      {icon ?? <InboxOutlined style={{ fontSize: 36 }} />}
      <div className="page-empty-title">{title}</div>
      {description ? <div className="ui-muted">{description}</div> : null}
      {extra ? <div style={{ marginTop: 12 }}>{extra}</div> : null}
    </div>
  );
}
