import { getStoredToken, httpClient, post } from "./requestFactory";
import { BatchImportSummary, DdlParseResponse, DdlParsedTable } from "./types";

export function parseDdlSql(sqlText: string): Promise<DdlParseResponse> {
  return post<DdlParseResponse>("/ingestion/ddl/parse", { sql_text: sqlText });
}

export function commitDdlTables(payload: {
  database_id: number;
  owner?: string;
  overwrite_existing: boolean;
  tables: DdlParsedTable[];
}): Promise<BatchImportSummary> {
  return post<BatchImportSummary>("/ingestion/ddl/commit", payload);
}

export async function uploadImportFile(
  databaseId: number,
  file: File,
  overwriteExisting: boolean,
  owner?: string,
): Promise<BatchImportSummary> {
  const form = new FormData();
  form.append("database_id", String(databaseId));
  form.append("overwrite_existing", String(overwriteExisting));
  if (owner) form.append("owner", owner);
  form.append("file", file);
  const resp = await httpClient.post<BatchImportSummary>("/ingestion/import-file", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return resp.data;
}

export async function downloadExportFile(
  fmt: "json" | "csv" | "xlsx",
  databaseId?: number,
): Promise<void> {
  const baseUrl = import.meta.env.VITE_API_BASE_URL || "/api/v1";
  const qs = new URLSearchParams({ fmt });
  if (databaseId) qs.set("database_id", String(databaseId));
  const token = getStoredToken();
  const resp = await fetch(`${baseUrl}/ingestion/export?${qs.toString()}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!resp.ok) throw new Error(`导出失败 (${resp.status})`);
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `atlas_metadata.${fmt}`;
  a.click();
  URL.revokeObjectURL(url);
}
