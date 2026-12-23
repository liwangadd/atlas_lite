export interface PaginationPage<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AccessMeRead {
  ip: string;
  role: string;
}

export interface IpBindingRead {
  id: number;
  ip_address: string;
  role: string;
  remark?: string | null;
  created_at: string;
  updated_at: string;
}

export interface IpBindingCreate {
  ip_address: string;
  role: string;
  remark?: string;
}

export interface IpBindingUpdate {
  role: string;
  remark?: string;
}

export interface DataSourceRead {
  id: number;
  name: string;
  source_type: string;
  cluster_name?: string | null;
  host?: string | null;
  port?: number | null;
  owner?: string | null;
  description?: string | null;
  custom_attributes?: Record<string, unknown> | null;
  version: number;
  database_count: number;
  table_count: number;
  created_at: string;
  updated_at: string;
}

export interface DatabaseRead {
  id: number;
  data_source_id: number;
  data_source_name: string;
  source_type: string;
  name: string;
  display_name?: string | null;
  owner?: string | null;
  description?: string | null;
  custom_attributes?: Record<string, unknown> | null;
  version: number;
  table_count: number;
  created_at: string;
  updated_at: string;
}

export interface CatalogTreeNode {
  key: string;
  node_type: string;
  id: number;
  title: string;
  subtitle?: string | null;
  source_type?: string | null;
  table_type?: string | null;
  table_count: number;
  has_children: boolean;
  children: CatalogTreeNode[];
}

export interface CatalogOverviewRead {
  data_source_count: number;
  database_count: number;
  table_count: number;
  classification_count: number;
  data_sources: DataSourceRead[];
  databases: DatabaseRead[];
  classifications: ClassificationRead[];
  tree_roots: CatalogTreeNode[];
}

export interface EffectiveTagRead {
  classification_id: number;
  classification_name: string;
  color: string;
  source: "direct" | "propagated" | string;
  blocked: boolean;
  block_id?: number | null;
  block_reason?: string | null;
  attachment_id?: number | null;
  attributes_json?: Record<string, unknown> | null;
  propagate_to_lineage: boolean;
  propagate_to_columns: boolean;
  source_entity_type: string;
  source_entity_id: number;
  source_entity_name: string;
  propagation_path: string[];
}

export interface GlossaryTermBrief {
  id: number;
  name: string;
  category_id: number;
  category_name: string;
  abbreviation?: string | null;
  link_id?: number | null;
}

export interface ColumnCreatePayload {
  name: string;
  data_type: string;
  comment?: string | null;
  description?: string | null;
  remark?: string | null;
  ordinal_position?: number;
  is_primary_key?: boolean;
  is_nullable?: boolean;
  is_partition_key?: boolean;
  default_value?: string | null;
}

export interface ColumnRead {
  id: number;
  table_id: number;
  name: string;
  data_type: string;
  comment?: string | null;
  description?: string | null;
  remark?: string | null;
  ordinal_position: number;
  is_primary_key: boolean;
  is_nullable: boolean;
  is_partition_key: boolean;
  default_value?: string | null;
  custom_attributes?: Record<string, unknown> | null;
  tags: EffectiveTagRead[];
  terms: GlossaryTermBrief[];
  created_at: string;
  updated_at: string;
}

export interface TableListItem {
  id: number;
  database_id: number;
  database_name: string;
  data_source_id: number;
  data_source_name: string;
  source_type: string;
  name: string;
  display_name?: string | null;
  table_type: string;
  owner?: string | null;
  description?: string | null;
  storage_format?: string | null;
  tags: EffectiveTagRead[];
  terms: GlossaryTermBrief[];
  is_favorited: boolean;
  version: number;
  updated_at: string;
}

export interface TableDetailRead extends TableListItem {
  ddl_sql?: string | null;
  custom_attributes?: Record<string, unknown> | null;
  columns: ColumnRead[];
  upstream_count: number;
  downstream_count: number;
  created_at: string;
}

export interface ClassificationRead {
  id: number;
  name: string;
  description?: string | null;
  color: string;
  parent_id?: number | null;
  attribute_defs?: Array<{ name: string; type?: string; required?: boolean }> | null;
  attached_count: number;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface TaggedAssetItem {
  entity_type: string;
  entity_id: number;
  entity_name: string;
  table_id: number;
  table_name: string;
  database_name: string;
  data_source_name: string;
  source: string;
  propagate_to_lineage: boolean;
  propagate_to_columns: boolean;
  attributes_json?: Record<string, unknown> | null;
}

export interface LineageProcessRead {
  id: number;
  name: string;
  process_type: string;
  owner?: string | null;
  description?: string | null;
  sql_text?: string | null;
  custom_attributes?: Record<string, unknown> | null;
  input_table_ids: number[];
  output_table_ids: number[];
  input_table_names: string[];
  output_table_names: string[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface LineageGraphNode {
  id: string;
  node_type: "table" | "process" | string;
  entity_id: number;
  label: string;
  subtitle: string;
  table_type?: string | null;
  source_type?: string | null;
  process_type?: string | null;
  owner?: string | null;
  is_center: boolean;
  tags: Array<{ name: string; color: string; source: string }>;
}

export interface LineageGraphEdge {
  id: string;
  source: string;
  target: string;
  direction: string;
  edge_id: number;
}

export interface LineageGraphResponse {
  center_table_id?: number | null;
  nodes: LineageGraphNode[];
  edges: LineageGraphEdge[];
}

export interface GlossaryCategoryRead {
  id: number;
  name: string;
  description?: string | null;
  parent_id?: number | null;
  term_count: number;
  created_at: string;
  updated_at: string;
}

export interface LinkedAssetRead {
  link_id: number;
  entity_type: string;
  entity_id: number;
  entity_name: string;
  table_id: number;
  table_name: string;
  database_name: string;
  data_source_name: string;
  created_by?: string | null;
}

export interface GlossaryTermRead {
  id: number;
  category_id: number;
  category_name: string;
  name: string;
  short_description?: string | null;
  long_description?: string | null;
  abbreviation?: string | null;
  usage_example?: string | null;
  owner?: string | null;
  version: number;
  linked_count: number;
  linked_assets: LinkedAssetRead[];
  created_at: string;
  updated_at: string;
}

export interface SearchResultItem {
  entity_type: string;
  entity_id: number;
  title: string;
  subtitle: string;
  display_name?: string | null;
  description?: string | null;
  table_id?: number | null;
  table_display_name?: string | null;
  data_source_name?: string | null;
  database_name?: string | null;
  source_type?: string | null;
  table_type?: string | null;
  owner?: string | null;
  tags: Array<{ name: string; color: string; source: string }>;
}

export interface FacetBucket {
  value: string;
  label: string;
  count: number;
}

export interface SearchResponse {
  items: SearchResultItem[];
  total: number;
  page: number;
  page_size: number;
  facets: Record<string, FacetBucket[]>;
}

export interface QuickSearchItem {
  entity_type: string;
  entity_id: number;
  title: string;
  subtitle: string;
  display_name?: string | null;
  table_display_name?: string | null;
  path: string;
}

export interface DdlParsedTable {
  name: string;
  display_name?: string | null;
  table_type: string;
  description?: string | null;
  storage_format?: string | null;
  raw_sql: string;
  columns: ColumnCreatePayload[];
}

export interface DdlParseResponse {
  tables: DdlParsedTable[];
  warnings: string[];
}

export interface BatchImportSummary {
  created_tables: number;
  updated_tables: number;
  skipped_tables: number;
  created_columns: number;
  errors: string[];
}

export interface AuditLogRead {
  id: number;
  created_at: string;
  actor_id?: number | null;
  actor_name: string;
  actor_ip?: string | null;
  action: string;
  entity_type: string;
  entity_id?: number | null;
  entity_label?: string | null;
  summary?: string | null;
  changes?: Array<{ field: string; label: string; before: unknown; after: unknown }> | null;
  request_method?: string | null;
  request_path?: string | null;
}

export interface FavoriteRead {
  id: number;
  client_ip: string;
  entity_type: string;
  entity_id: number;
  entity_name: string;
  subtitle: string;
  note?: string | null;
  table_id?: number | null;
  created_at: string;
}

export interface FavoriteListResponse extends PaginationPage<FavoriteRead> {
  type_counts: Record<string, number>;
}

export interface SavedSearchRead {
  id: number;
  client_ip: string;
  name: string;
  keyword?: string | null;
  filters_json?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}
