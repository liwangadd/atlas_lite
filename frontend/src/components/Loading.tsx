import { Spin } from "antd";
import { SPIN_SIZE } from "../utils/loading";

interface PageLoadingProps {
  tip?: string;
}

export function PageLoading({ tip = "加载中..." }: PageLoadingProps) {
  return (
    <div className="page-loading-box">
      <Spin size={SPIN_SIZE} tip={tip} />
    </div>
  );
}
