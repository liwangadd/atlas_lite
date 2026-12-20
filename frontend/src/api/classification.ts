import { del, get, post, put } from "./requestFactory";
import { ClassificationRead, EffectiveTagRead, TaggedAssetItem } from "./types";

export function fetchClassifications(): Promise<ClassificationRead[]> {
  return get<ClassificationRead[]>("/classifications");
}

export function createClassification(payload: {
  name: string;
  description?: string;
  color: string;
  parent_id?: number | null;
}): Promise<ClassificationRead> {
  return post<ClassificationRead>("/classifications", payload);
}

export function updateClassification(
  id: number,
  payload: Record<string, unknown>,
): Promise<ClassificationRead> {
  return put<ClassificationRead>(`/classifications/${id}`, payload);
}

export function deleteClassification(id: number): Promise<void> {
  return del(`/classifications/${id}`);
}

export function fetchClassificationAssets(id: number): Promise<TaggedAssetItem[]> {
  return get<TaggedAssetItem[]>(`/classifications/${id}/assets`);
}

export function fetchEntityTags(entityType: string, entityId: number): Promise<EffectiveTagRead[]> {
  return get<EffectiveTagRead[]>(`/classifications/entity/${entityType}/${entityId}`);
}

export function attachTag(payload: {
  entity_type: "table" | "column";
  entity_id: number;
  classification_id: number;
  propagate_to_lineage: boolean;
  propagate_to_columns: boolean;
  attributes_json?: Record<string, unknown>;
}): Promise<{ id: number }> {
  return post<{ id: number }>("/classifications/attach", payload);
}

export function updateTagAttachment(
  attachmentId: number,
  payload: {
    propagate_to_lineage?: boolean;
    propagate_to_columns?: boolean;
    attributes_json?: Record<string, unknown>;
  },
): Promise<unknown> {
  return put(`/classifications/attachments/${attachmentId}`, payload);
}

export function detachTag(attachmentId: number): Promise<void> {
  return del(`/classifications/attachments/${attachmentId}`);
}

export function blockPropagation(payload: {
  entity_type: "table" | "column";
  entity_id: number;
  classification_id: number;
  source_entity_type: "table" | "column";
  source_entity_id: number;
  reason?: string;
}): Promise<{ id: number }> {
  return post<{ id: number }>("/classifications/blocks", payload);
}

export function unblockPropagation(blockId: number): Promise<void> {
  return del(`/classifications/blocks/${blockId}`);
}
