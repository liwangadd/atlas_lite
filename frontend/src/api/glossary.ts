import { del, get, post, put } from "./requestFactory";
import { GlossaryCategoryRead, GlossaryTermRead } from "./types";

export function fetchGlossaryCategories(): Promise<GlossaryCategoryRead[]> {
  return get<GlossaryCategoryRead[]>("/glossary/categories");
}

export function createGlossaryCategory(payload: {
  name: string;
  description?: string;
  parent_id?: number | null;
}): Promise<GlossaryCategoryRead> {
  return post<GlossaryCategoryRead>("/glossary/categories", payload);
}

export function deleteGlossaryCategory(id: number): Promise<void> {
  return del(`/glossary/categories/${id}`);
}

export function fetchGlossaryTerms(params?: {
  category_id?: number;
  keyword?: string;
}): Promise<GlossaryTermRead[]> {
  return get<GlossaryTermRead[]>("/glossary/terms", { params });
}

export function createGlossaryTerm(payload: {
  category_id: number;
  name: string;
  abbreviation?: string;
  short_description?: string;
  long_description?: string;
  usage_example?: string;
  owner?: string;
}): Promise<GlossaryTermRead> {
  return post<GlossaryTermRead>("/glossary/terms", payload);
}

export function updateGlossaryTerm(
  id: number,
  payload: Record<string, unknown>,
): Promise<GlossaryTermRead> {
  return put<GlossaryTermRead>(`/glossary/terms/${id}`, payload);
}

export function deleteGlossaryTerm(id: number): Promise<void> {
  return del(`/glossary/terms/${id}`);
}

export function linkTerm(payload: {
  term_id: number;
  entity_type: "table" | "column";
  entity_id: number;
}): Promise<{ id: number }> {
  return post<{ id: number }>("/glossary/links", payload);
}

export function unlinkTerm(linkId: number): Promise<void> {
  return del(`/glossary/links/${linkId}`);
}
