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

export function quickSearch(keyword: string): Promise<QuickSearchItem[]> {
  return get<QuickSearchItem[]>("/search/quick", { params: { keyword, limit: 12 } });
}
