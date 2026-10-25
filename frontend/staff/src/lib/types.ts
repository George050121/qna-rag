export interface RagSettings {
  course_id: number;
  enabled: boolean;
  live_profile_id: number | null;
  similarity_threshold: number;
  system_prompt: string;
  generation_model: string;
  updated_at: string | null;
  updated_by_user_id: string | null;
}

export interface MyCourse {
  id: number;
  name: string;
  semester: string;
  role: 'STUDENT' | 'STAFF';
}

export interface Category {
  id: number;
  course_id: number;
  name: string;
  description: string;
  created_at: string;
}

export interface AuthorSummary {
  id: string;
  display_name: string;
}

export interface QuestionSummary {
  id: number;
  course_id: number;
  title: string;
  status: 'OPEN' | 'CLOSED';
  author: AuthorSummary;
  categories: Category[];
  post_count: number;
  has_accepted_answer: boolean;
  created_at: string;
  updated_at: string;
}

export type ResourceType =
  | 'syllabus'
  | 'schedule'
  | 'repo_markdown'
  | 'repo_pdf'
  | 'historical_qa';

// A source an AI answer was grounded in, in retrieval order.
export interface Citation {
  resource_type: ResourceType;
  label: string;
  url: string;
  similarity: number;
}

export interface Post {
  id: number;
  question_id: number;
  author: AuthorSummary;
  author_role: 'STUDENT' | 'STAFF' | 'AI';
  kind: 'ANSWER' | 'FOLLOWUP';
  body: string;
  is_accepted: boolean;
  accepted_by: AuthorSummary | null;
  accepted_at: string | null;
  citations: Citation[];
  created_at: string;
}

export interface QuestionDetail {
  id: number;
  course_id: number;
  title: string;
  body: string;
  status: 'OPEN' | 'CLOSED';
  author: AuthorSummary;
  categories: Category[];
  posts: Post[];
  closed_by: AuthorSummary | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

// ---------------------------------------------------------------------------
// Ingestion (docs/design-rag.md, C.2, C.4, D.5)
// ---------------------------------------------------------------------------

export interface SlidingWindow {
  kind: 'sliding_window';
  size: number;
  overlap: number;
}

export interface SemanticChunker {
  kind: 'semantic';
  unit: 'sentence';
  similarity_threshold: number;
  max_size: number;
  overflow: { size: number; overlap: number };
}

export type Fallback = SlidingWindow | SemanticChunker;

export interface IngestionProfile {
  id: number;
  course_id: number;
  name: string;
  embedding_model: string;
  query_prefix: string;
  document_prefix: string;
  max_embed_tokens: number;
  chunking: Record<string, Fallback>;
  frozen: boolean;
  collection_name: string;
  created_at: string;
}

// A registered resource's kind (resources.resource_type), not a chunk's.
export type CourseResourceType = 'SYLLABUS' | 'SCHEDULE' | 'REPOSITORY';
export type SyncStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED';

export interface CourseResource {
  id: number;
  course_id: number;
  resource_type: CourseResourceType;
  title: string;
  provided_via: 'URL' | 'UPLOAD';
  source_base: string;
  sync_status: SyncStatus;
  sync_error: string | null;
  last_synced_hash: string | null;
  last_synced_at: string | null;
  created_at: string;
}

export interface UploadPreview {
  source_base: string;
  files: { rel_path: string; link_path: string }[];
  skipped: { name: string; reason: string }[];
}

export interface ResourceChunk {
  id: string;
  chunk_index: number;
  section_path: string;
  rel_path: string; // file inside a repository upload; '' otherwise
  frag_status: string;
  frag_note: string;
  citation_url: string;
  text: string;
}
