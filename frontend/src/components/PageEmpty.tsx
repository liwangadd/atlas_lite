import { ReactNode } from "react";
import { InboxOutlined } from "@ant-design/icons";

interface PageEmptyProps {
  title: string;
  description?: string;
  extra?: ReactNode;
}

export function PageEmpty({ title, description, extra }: PageEmptyProps) {
  return (
    <div className="page-empty-box">
      <InboxOutlined style={{ fontSize: 36 }} />
      <div className="page-empty-title">{title}</div>
      {description ? <div className="ui-muted">{description}</div> : null}
      {extra ? <div style={{ marginTop: 12 }}>{extra}</div> : null}
    </div>
  );
}
