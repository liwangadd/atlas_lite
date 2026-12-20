import { get } from "./requestFactory";
import { AuditLogRead, PaginationPage } from "./types";

export interface AuditLogParams {
  page?: number;
  page_size?: number;
  entity_type?: string;
  entity_id?: number;
  action?: string;
  actor_name?: string;
  keyword?: string;
}

export function fetchAuditLogs(params: AuditLogParams): Promise<PaginationPage<AuditLogRead>> {
  return get<PaginationPage<AuditLogRead>>("/audit/logs", { params });
}
