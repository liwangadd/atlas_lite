import { ReactNode } from "react";
import { ArrowLeftOutlined } from "@ant-design/icons";
import { Button } from "antd";

interface PageHeaderProps {
  title: string;
  tags?: ReactNode;
  extra?: ReactNode;
  onBack?: () => void;
}

export function PageHeader({ title, tags, extra, onBack }: PageHeaderProps) {
  return (
    <div className="page-header">
      <div className="page-header-left">
        <div className="page-header-title-row">
          {onBack ? (
            <Button
              type="text"
              size="small"
              icon={<ArrowLeftOutlined />}
              onClick={onBack}
              aria-label="返回"
            />
          ) : null}
          <h1 className="page-title">{title}</h1>
          {tags}
        </div>
      </div>
      {extra ? <div className="page-actions">{extra}</div> : null}
    </div>
  );
}
