import { del, get, post, put } from "./requestFactory";
import {
  CatalogOverviewRead,
  CatalogTreeNode,
  ColumnCreatePayload,
  ColumnRead,
  DataSourceRead,
  DatabaseRead,
  PaginationPage,
  TableDetailRead,
  TableListItem,
} from "./types";

export function fetchCatalogTree(parentKey?: string): Promise<CatalogTreeNode[]> {
  return get<CatalogTreeNode[]>("/catalog/tree", {
    params: parentKey ? { parent_key: parentKey } : undefined,
  });
}

export function fetchCatalogOverview(): Promise<CatalogOverviewRead> {
  return get<CatalogOverviewRead>("/catalog/overview");
}

export function fetchDataSources(): Promise<DataSourceRead[]> {
  return get<DataSourceRead[]>("/catalog/data-sources");
}

export function createDataSource(payload: Partial<DataSourceRead>): Promise<DataSourceRead> {
  return post<DataSourceRead>("/catalog/data-sources", payload);
}

export function updateDataSource(
  id: number,
  payload: Partial<DataSourceRead>,
): Promise<DataSourceRead> {
  return put<DataSourceRead>(`/catalog/data-sources/${id}`, payload);
}

export function deleteDataSource(id: number): Promise<void> {
  return del(`/catalog/data-sources/${id}`);
}

export function fetchDatabases(dataSourceId?: number): Promise<DatabaseRead[]> {
  return get<DatabaseRead[]>("/catalog/databases", {
    params: dataSourceId ? { data_source_id: dataSourceId } : undefined,
  });
}

export function createDatabase(payload: Partial<DatabaseRead>): Promise<DatabaseRead> {
  return post<DatabaseRead>("/catalog/databases", payload);
}

export function deleteDatabase(id: number): Promise<void> {
  return del(`/catalog/databases/${id}`);
}

export interface TableListParams {
  page?: number;
  page_size?: number;
  data_source_id?: number;
  database_id?: number;
  table_type?: string;
  owner?: string;
  classification_id?: number;
  keyword?: string;
}

export function fetchTables(params: TableListParams): Promise<PaginationPage<TableListItem>> {
  return get<PaginationPage<TableListItem>>("/catalog/tables", { params });
}

export function fetchTableDetail(tableId: number): Promise<TableDetailRead> {
  return get<TableDetailRead>(`/catalog/tables/${tableId}`);
}

export function createTable(payload: Record<string, unknown>): Promise<TableDetailRead> {
  return post<TableDetailRead>("/catalog/tables", payload);
}

export function updateTable(
  tableId: number,
  payload: Record<string, unknown>,
): Promise<TableDetailRead> {
  return put<TableDetailRead>(`/catalog/tables/${tableId}`, payload);
}

export function deleteTable(tableId: number): Promise<void> {
  return del(`/catalog/tables/${tableId}`);
}

export function createColumn(tableId: number, payload: ColumnCreatePayload): Promise<ColumnRead> {
  return post<ColumnRead>(`/catalog/tables/${tableId}/columns`, payload);
}

export function updateColumn(colId: number, payload: Record<string, unknown>): Promise<ColumnRead> {
  return put<ColumnRead>(`/catalog/columns/${colId}`, payload);
}

export function deleteColumn(colId: number): Promise<void> {
  return del(`/catalog/columns/${colId}`);
}
