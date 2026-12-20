import { del, get, post } from "./requestFactory";
import { FavoriteRead, SavedSearchRead } from "./types";

export function fetchFavorites(): Promise<FavoriteRead[]> {
  return get<FavoriteRead[]>("/workspace/favorites");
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

export function fetchSavedSearches(): Promise<SavedSearchRead[]> {
  return get<SavedSearchRead[]>("/workspace/saved-searches");
}

export function createSavedSearch(payload: {
  name: string;
  keyword?: string;
  filters_json?: Record<string, unknown>;
}): Promise<SavedSearchRead> {
  return post<SavedSearchRead>("/workspace/saved-searches", payload);
}

export function deleteSavedSearch(id: number): Promise<void> {
  return del(`/workspace/saved-searches/${id}`);
}
