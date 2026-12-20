import { del, get, post } from "./requestFactory";
import { FavoriteListResponse, SavedSearchRead } from "./types";

export interface FavoriteListParams {
  keyword?: string;
  entity_type?: string;
  sort_by?: "created_at" | "name";
  sort_order?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

export function fetchFavorites(
  params: FavoriteListParams = {},
  options: { signal?: AbortSignal } = {},
): Promise<FavoriteListResponse> {
  return get<FavoriteListResponse>("/workspace/favorites", {
    params,
    signal: options.signal,
  });
}

export function toggleFavorite(payload: {
  entity_type: string;
  entity_id: number;
  note?: string;
}): Promise<{ favorited: boolean; id?: number }> {
  return post<{ favorited: boolean; id?: number }>("/workspace/favorites/toggle", payload);
}

export function removeFavorite(id: number): Promise<void> {
  return del(`/workspace/favorites/${id}`);
}

export function createSavedSearch(payload: {
  name: string;
  keyword?: string;
  filters_json?: Record<string, unknown>;
}): Promise<SavedSearchRead> {
  return post<SavedSearchRead>("/workspace/saved-searches", payload);
}
