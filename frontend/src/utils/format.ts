export const EMPTY_TEXT = "—";

export function formatDateTime(value?: string | null): string {
  if (!value) return EMPTY_TEXT;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatDiffValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return EMPTY_TEXT;
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
