export type JobStatus = 'queued' | 'processing' | 'succeeded' | 'failed'

export interface PublicModel {
  id: string
  label: string
  enabled: boolean
  supports_reference_image: boolean
  max_reference_images: number
  supported_sizes: string[]
  base_credit_cost: number
  credit_cost: number
  credit_cost_by_size: Record<string, number>
  base_credit_cost_by_size: Record<string, number>
}

export interface UserGroupSummary {
  code: string
  name: string
  billing_multiplier_bps: number
  generated_retention_hours: number
  reference_retention_hours: number
  max_reference_images: number
}

export interface UserGroup extends UserGroupSummary {
  description: string
  is_enabled: boolean
  is_default: boolean
  user_count: number
  created_at: string
  updated_at: string
}

export interface PublicMetaResponse {
  site_name: string
  registration_enabled: boolean
  email_delivery_enabled: boolean
  vision_enabled?: boolean
  prompt_max_length: number
  polling_interval_ms: number
  example_prompts: string[]
  models: PublicModel[]
  viewer_group?: UserGroupSummary | null
}

export interface PublicGenerationStats {
  today_images: number
  total_images: number
}

export interface CreateJobRequest {
  prompt: string
  model: string
  size: ImageSize
  quality?: 'high' | null
  reference_image_id?: string | null
  reference_image_ids?: string[]
}

export interface ReferenceImageItem {
  thumbnail_url?: string | null
  evicted_image_ids?: string[]
  id: string
  filename: string
  content_type: string
  used_count: number
  created_at: string
  last_used_at: string | null
  media_state?: string
  media_expires_at?: string | null
}

export interface CreateJobResponse {
  job_id: string
  status: JobStatus
  poll_url: string
  credit_cost: number
  base_credit_cost: number | null
  billing_multiplier_bps: number | null
  group_code: string | null
  group_name: string | null
  balance_after: number
  billing_status: string
}

export interface JobDetailResponse {
  thumbnail_url?: string | null
  retention_kind?: string
  job_id: string
  status: JobStatus
  image_url: string | null
  prompt: string
  revised_prompt: string | null
  model: string
  model_label: string | null
  provider_name: string | null
  size: string
  quality?: 'high' | null
  aspect_ratio?: ImageAspectRatio | null
  error_message: string | null
  credit_cost: number
  base_credit_cost?: number | null
  billing_multiplier_bps?: number | null
  group_code?: string | null
  group_name?: string | null
  billing_status: string
  refunded_at: string | null
  created_at: string
  finished_at: string | null
  media_state?: string
  media_expires_at?: string | null
}

export interface GalleryItem {
  job_id: string
  image_url: string
  prompt: string
  revised_prompt: string | null
  model: string
  size: string
  aspect_ratio?: ImageAspectRatio | null
  finished_at: string
  username?: string | null
  is_public?: boolean
  is_prompt_public?: boolean
  is_favorite?: boolean
  tags?: string[] | null
  like_count?: number
  liked_by_me?: boolean
  group_code?: string | null
  group_name?: string | null
  billing_multiplier_bps?: number
  media_state?: string
  media_expires_at?: string | null
}

export type ImageAspectRatio = 'auto' | '1:1' | '3:4' | '9:16' | '4:3' | '16:9'
export type ImageSize =
  | 'auto'
  | '1024x1024'
  | '1280x720'
  | '720x1280'
  | '1792x1024'
  | '1024x1792'
  | '1536x1024'
  | '1024x1536'
  | '2048x2048'
  | '2048x1152'
  | '1152x2048'
  | '3840x2160'
  | '2160x3840'

export type BatchCount = number

export interface GalleryPageResponse {
  items: GalleryItem[]
  total: number
  page: number
  page_size: number
}

export interface PageResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface UserInfo {
  id: string
  username: string
  email: string | null
  display_name: string
  is_public: boolean
  credits: number
  group?: UserGroupSummary | null
  created_at: string
}

export interface CreditTransactionItem {
  id: string
  transaction_type: string
  job_id: string | null
  model_label: string | null
  billing_status: string | null
  related_transaction_id: string | null
  amount: number
  balance_after: number
  reason: string
  created_at: string
}

export interface RedemptionCodeItem {
  id: string
  code: string
  credits: number
  used_by: string | null
  used_at: string | null
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
}

export type EmailCodePurpose = 'register' | 'reset_password'

export interface EmailCodeResponse {
  message: string
  expires_in: number
  retry_after: number
}

export type AnnouncementLevel = 'info' | 'warning' | 'critical'
export type AnnouncementAudience = 'all' | 'authenticated' | 'unbound_email'

export interface AnnouncementItem {
  id: string
  title: string
  content: string
  level: AnnouncementLevel
  audience: AnnouncementAudience
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface AdminJobItem {
  media_state: string
  media_expires_at: string | null
  job_id: string
  status: string
  prompt: string
  revised_prompt: string | null
  model: string
  size: string
  aspect_ratio: string
  username: string | null
  error_message: string | null
  provider_job_meta: Record<string, unknown> | null
  image_url: string | null
  reference_image_filename: string | null
  model_label: string | null
  provider_name: string | null
  credit_cost: number
  billing_status: string
  refunded_at: string | null
  execution_claimed: boolean
  lease_expires_at: string | null
  outbox_status: string | null
  outbox_attempts: number
  outbox_published_at: string | null
  outbox_last_error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export type AdminJobPage = PageResponse<AdminJobItem>

export interface AdminMetricItem {
  label: string
  total: number
  succeeded: number
  failed: number
  credits: number
}

export interface AdminOverview {
  window: '24h' | '7d' | '30d'
  total_jobs: number
  succeeded_jobs: number
  failed_jobs: number
  queued_jobs: number
  processing_jobs: number
  success_rate: number
  p50_seconds: number | null
  p95_seconds: number | null
  avg_generation_seconds: number | null
  avg_total_seconds: number | null
  generation_duration_samples: number
  total_duration_samples: number
  refunded_credits: number
  refund_count: number
  active_users: number
  top_errors: Array<{ message: string; count: number }>
  models: AdminMetricItem[]
  providers: AdminMetricItem[]
}

export interface AdminHealth {
  status: string
  components: Record<string, { status: string; [key: string]: unknown }>
}

export interface UpstreamProvider {
  vision_model?: string | null
  vision_protocol?: string | null
  id: string
  name: string
  base_url: string
  api_key: string
  timeout_seconds: number
  default_size: string
  default_quality: string
  default_output_format: string
  default_output_compression: number
  default_background: string
  default_moderation: string
}

export interface ModelConfig {
  id: string
  provider_id: string
  label: string
  enabled: boolean
  supports_reference_image: boolean
  max_reference_images: number
  supported_sizes: string[]
  sort_order: number
  credit_cost: number
  credit_cost_by_size: Record<string, number>
}

export interface InspirationItem {
  thumbnail_url?: string | null
  id: string
  title: string
  description: string | null
  prompt: string
  image_url: string
  source: string
  source_url: string | null
  author_name: string | null
  author_url: string | null
  language: string
  categories: string[] | null
  is_featured: boolean
  like_count: number
  created_at: string
}

export interface InspirationFeedResponse {
  items: InspirationItem[]
  total: number
  offset: number
  limit: number
}

export interface AdminInspirationItem extends InspirationItem {
  image_object_key: string | null
  external_id: string | null
  updated_at: string
}

export interface AdminInspirationCandidate {
  job_id: string
  prompt: string
  revised_prompt: string | null
  image_url: string | null
  username: string | null
  display_name: string | null
  tags: string[] | null
  finished_at: string | null
}

export interface BatchCreateInspirationsResponse {
  created: number
  skipped: number
  errors: string[]
}
