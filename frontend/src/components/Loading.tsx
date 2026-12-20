import { Spin } from "antd";

interface PageLoadingProps {
  tip?: string;
}

export function PageLoading({ tip = "加载中..." }: PageLoadingProps) {
  return (
    <div className="page-loading-box">
      <Spin size="large" tip={tip} />
    </div>
  );
}
