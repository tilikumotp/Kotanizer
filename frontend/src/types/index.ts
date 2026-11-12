export interface Heading {
  level: number;
  text: string;
  page: number;
}

export interface Section {
  heading: string | null;
  paragraphs: string[];
  tables: string[][][];
  code_blocks: string[];
  equations: string[];
}

export interface DocumentAst {
  file_path: string;
  sha256_hash: string;
  file_size: number;
  extension: string;
  page_count: number;
  title: string;
  headings: Heading[];
  sections: Section[];
  defined_terms: string[];
  referenced_terms: string[];
  explicit_sequence_signals: { kind: string; value: string; number?: number; date_iso?: string }[];
  figures?: Figure[];
  modified_at?: string;
}

export interface Figure {
  id: string;
  page: number;
  width_px: number;
  height_px: number;
  section: number;
  caption: string;
}

export interface ParseResponse {
  document: DocumentAst;
  cached: boolean;
}

export interface ClusterSimilarDoc {
  path: string;
  similarity: number;
}

export interface ClusterResult {
  cluster_id: number;
  folder_name: string;
  document_paths: string[];
  existing_folder?: string | null;
  confidence?: Record<string, number>;
  reasons?: Record<string, string>;
  similar?: Record<string, ClusterSimilarDoc[]>;
}

export interface SequenceEdge {
  source: string;
  target: string;
  weight: number;
  reason: string;
}

export interface GapWarning {
  kind: string;
  before_path?: string;
  after_path?: string;
  missing_number?: number;
  inferred_topic?: string;
  details: string;
}

export interface DuplicatePair {
  first_path: string;
  second_path: string;
  similarity: number;
  recommended_primary: string;
  archive_path: string;
}

export interface Analysis {
  clusters: ClusterResult[];
  ordered_paths: string[];
  edges: SequenceEdge[];
  gaps: GapWarning[];
  duplicates: DuplicatePair[];
  embedding_provider?: string;
}

export interface PlanOperation {
  original_path: string;
  new_path: string;
  op_type: "move" | "rename";
  file_hash: string;
  reason: string;
}

export interface DiffTreeNode {
  name: string;
  path: string;
  action: string;
  children: DiffTreeNode[];
}

export interface DryRunPlan {
  batch_id: string;
  root_folder: string;
  operations: PlanOperation[];
  current_tree: DiffTreeNode[];
  tree: DiffTreeNode[];
}

export interface TransactionBatch {
  batch_id: string;
  created_at: string;
  root_folder: string;
  operation_type: string;
  status: string;
  summary_json: {
    count?: number;
    skipped_count?: number;
    source_path?: string;
    output_path?: string;
    target_path?: string;
    source_paths?: string[];
  };
}

export interface FolderEntry {
  name: string;
  path: string;
  doc_count: number;
}

export interface QuickLocation {
  label: string;
  path: string;
  kind: "shortcut" | "drive" | string;
}

export interface BrowseFoldersResponse {
  current_path: string;
  parent_path: string | null;
  folders: FolderEntry[];
  current_doc_count: number;
  quick_locations: QuickLocation[];
}

export type SearchMode = "hybrid" | "fts" | "dense";

export interface LibraryRow {
  sha256: string;
  file_path: string;
  title: string;
  updated_at: string;
  chars: number;
}

export interface LibraryStatus {
  documents: number;
  fts_indexed: number;
  fts_available: boolean;
  needs_reindex: boolean;
  embedding_provider: string;
}

export interface LibraryResponse {
  documents: LibraryRow[];
  status: LibraryStatus;
}

export interface ReindexResponse {
  reindexed: number;
  documents: number;
}

export interface SearchHit {
  sha256: string;
  file_path: string;
  title: string;
  /** Raw text with \x01/\x02 sentinels around matches; the UI renders them as <mark>. */
  snippet: string;
  fts_score: number | null;
  dense_score: number | null;
  score: number;
}

export interface SearchResponse {
  query: string;
  mode: string;
  engine: string;
  total: number;
  hits: SearchHit[];
}
