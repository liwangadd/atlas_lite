import { del, get, post, put } from "./requestFactory";
import { LineageGraphResponse, LineageProcessRead } from "./types";

export function fetchLineageGraph(params?: {
  table_id?: number;
  direction?: "both" | "upstream" | "downstream";
  depth?: number;
}): Promise<LineageGraphResponse> {
  return get<LineageGraphResponse>("/lineage/graph", { params });
}

export function fetchProcesses(keyword?: string): Promise<LineageProcessRead[]> {
  return get<LineageProcessRead[]>("/lineage/processes", {
    params: keyword ? { keyword } : undefined,
  });
}

export function createProcess(payload: {
  name: string;
  process_type: string;
  owner?: string;
  description?: string;
  sql_text?: string;
  input_table_ids: number[];
  output_table_ids: number[];
}): Promise<LineageProcessRead> {
  return post<LineageProcessRead>("/lineage/processes", payload);
}

export function updateProcess(
  id: number,
  payload: Record<string, unknown>,
): Promise<LineageProcessRead> {
  return put<LineageProcessRead>(`/lineage/processes/${id}`, payload);
}

export function deleteProcess(id: number): Promise<void> {
  return del(`/lineage/processes/${id}`);
}

export function deleteEdge(edgeId: number): Promise<void> {
  return del(`/lineage/edges/${edgeId}`);
}
