import { useMemo } from "react";
import { message } from "antd";

interface MessageApi {
  success: (content: string) => void;
  error: (content: string) => void;
  warning: (content: string) => void;
}

export function useMessageApi(): MessageApi {
  // 返回值必须引用稳定：页面普遍把 msg 放进 useCallback 依赖，
  // 每次渲染返回新对象会重建回调并让 useEffect 反复触发（无限请求循环）。
  return useMemo(
    () => ({
      success: (content: string) => {
        message.success(content);
      },
      error: (content: string) => {
        message.error(content);
      },
      warning: (content: string) => {
        message.warning(content);
      },
    }),
    [],
  );
}
