import axios from "axios";

export function getErrorMessage(err: unknown, fallback = "请求失败，请稍后重试"): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as { detail?: string } | undefined;
    if (data?.detail) return data.detail;
    if (err.message) return err.message;
  }
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}
