import { get } from "./requestFactory";
import { QuickSearchItem, SearchResponse } from "./types";

export interface SearchParams {
  keyword?: string;
  entity_type?: string;
  source_type?: string;
  data_source_id?: number;
  database_id?: number;
  classification_id?: number;
  owner?: string;
  page?: number;
  page_size?: number;
}

export function searchAssets(params: SearchParams): Promise<SearchResponse> {
  return get<SearchResponse>("/search", { params });
}

export function quickSearch(
  keyword: string,
  entityType?: string,
  limit = 12,
): Promise<QuickSearchItem[]> {
  const params: Record<string, string | number> = { keyword, limit };
  if (entityType) params.entity_type = entityType;
  return get<QuickSearchItem[]>("/search/quick", { params });
}
