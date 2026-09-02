export type ScreeningSummary = {
  decision: 'IGNORE' | 'WATCH' | 'RESEARCH' | 'DEEP_ANALYZE';
  personal_relevance_score: number;
  trend_score: number;
  test_worthiness_score: number;
  reason: string;
  categories: string[];
};

export type ResearchSummary = {
  id: string;
  executive_summary: string;
  test_recommendation: string;
  created_at: string;
};

export type ProjectItem = {
  id: string;
  title: string;
  description: string | null;
  canonical_url: string;
  status: string;
  favorite: boolean;
  source_names: string[];
  stars: number | null;
  trend_percent: number | null;
  last_commit_at: string | null;
  screening: ScreeningSummary | null;
  research: ResearchSummary | null;
  test: {
    test_level: 'L1' | 'L2' | 'L3';
    status: string;
    confidence: 'A' | 'B' | 'C' | 'D';
    security_decision: 'ELIGIBLE_FOR_L2' | 'APPROVAL_REQUIRED' | 'BLOCKED' | 'INSUFFICIENT_EVIDENCE' | null;
    safety_score: number | null;
    score: number | null;
  } | null;
};

export type ProjectListResponse = {
  items: ProjectItem[];
  total: number;
  limit: number;
  offset: number;
};

export type ResearchEvidence = {
  evidence_type: 'OFFICIAL_CLAIM' | 'EXTERNAL_EVIDENCE' | 'SYSTEM_INFERENCE' | 'TEST_EVIDENCE';
  statement: string;
  source_title: string | null;
  source_url: string | null;
};

export type ProjectDetail = ProjectItem & {
  primary_language: string | null;
  license_spdx: string | null;
  topics: string[];
  repository_created_at: string | null;
  repository_updated_at: string | null;
  latest_release: Record<string, unknown> | null;
  research_report: {
    analysis?: Record<string, unknown>;
  } | null;
  evidence: ResearchEvidence[];
};

export type DashboardData = {
  data_state: 'ready' | 'empty';
  discovered_today: number;
  waiting_approval: number;
  pending_content_review: number;
  completed_today: number;
  daily_cost_cny: string;
  daily_budget_cny: string;
  provider_configured: boolean;
  top_projects: ProjectItem[];
  latest_job: {
    id: string;
    job_type: string;
    completed_at: string | null;
    result: Record<string, unknown> | null;
  } | null;
  automation: {
    status: 'NOT_STARTED' | 'SCHEDULED' | 'HEALTHY' | 'ATTENTION';
    source_count: number;
    last_run_at: string | null;
    next_run_at: string | null;
    message: string;
    runner_state: 'NOT_STARTED' | 'RUNNING' | 'STOPPED' | 'STALE';
  };
};

export type TestProjectOption = {
  id: string;
  title: string;
  description: string | null;
  priority_score: number | null;
};

export type TestQueueItem = {
  job_id: string;
  project_id: string;
  project_title: string;
  test_level: 'L1' | 'L2' | 'L3';
  status: string;
  created_at: string;
  error_message: string | null;
};

export type TestRunItem = {
  id: string;
  project_id: string;
  project_title: string;
  test_level: 'L1' | 'L2' | 'L3';
  status: string;
  confidence: 'A' | 'B' | 'C' | 'D';
  security_decision: 'ELIGIBLE_FOR_L2' | 'APPROVAL_REQUIRED' | 'BLOCKED' | 'INSUFFICIENT_EVIDENCE' | null;
  safety_score: number | null;
  score: number | null;
  conclusion: string | null;
  requires_approval: boolean;
  source_commit_sha: string | null;
  completed_at: string | null;
  official_test_result: string | null;
};

export type TestLabData = {
  data_state: 'ready' | 'empty';
  available_projects: TestProjectOption[];
  queue: TestQueueItem[];
  runs: TestRunItem[];
};

export type TestRunDetail = TestRunItem & {
  policy_version: string;
  source_ref: string | null;
  environment: Record<string, unknown>;
  static_report: Record<string, unknown>;
  runtime_report: Record<string, unknown>;
  started_at: string | null;
  error_message: string | null;
  findings: Array<{
    code: string;
    severity: string;
    policy_action: string;
    title: string;
    detail: string;
    source_path: string;
    source_url: string;
    line_number: number;
    evidence_excerpt: string | null;
  }>;
  artifacts: Array<{
    category: string;
    path: string;
    source_url: string;
    object_sha: string | null;
    size_bytes: number | null;
    inspected: boolean;
    content_truncated: boolean;
  }>;
  evidence: Array<{
    evidence_key: string;
    evidence_type: 'LOG' | 'SCREENSHOT' | 'METRIC' | 'REPORT';
    title: string;
    storage_uri: string | null;
    content_text: string | null;
    content_sha256: string | null;
    metadata_json: Record<string, unknown>;
  }>;
  claim_verifications: Array<{
    claim: string;
    source_url: string | null;
    status: 'VERIFIED' | 'PARTIALLY_VERIFIED' | 'NOT_VERIFIED' | 'FAILED' | 'NOT_TESTED';
    evidence_id: string | null;
    result: string;
  }>;
};

export type PersonaSuggestion = {
  id: string;
  target: 'PERSONA' | 'VOICE' | 'CONTENT_RULE';
  target_key: string;
  proposed_value: Record<string, unknown>;
  reason: string;
  evidence_refs: string[];
  evidence_count: number;
  status: 'PENDING' | 'ACCEPTED' | 'REJECTED';
  resolved_value: Record<string, unknown> | null;
  resolved_at: string | null;
  created_at: string;
};

export type PersonaData = {
  initialized: boolean;
  profile: {
    id: string;
    long_term_persona: Record<string, unknown>;
    style_memory: Record<string, unknown>;
    recent_taste: Record<string, unknown>;
    version: number;
    updated_at: string;
  } | null;
  voice_preferences: Array<{
    id: string;
    preference_key: string;
    category: string;
    statement: string;
  }>;
  content_rules: Array<{
    id: string;
    rule_key: string;
    statement: string;
    is_hard_rule: boolean;
    sort_order: number;
  }>;
  examples: Array<{
    id: string;
    example_type: 'SATISFIED' | 'USER_FINAL' | 'PERFORMING' | 'AI_ORIGINAL' | 'NEGATIVE';
    title: string;
    content: string;
    topics: string[];
    source_url: string | null;
    note: string | null;
    created_at: string;
  }>;
  learning_events: PersonaLearningEvent[];
  suggestions: PersonaSuggestion[];
};

export type ContentDraftItem = {
  id: string;
  project_id: string;
  project_title: string;
  channel: 'X' | 'XIAOHONGSHU';
  status: 'DRAFT' | 'READY' | 'PUBLISHED';
  title: string;
  revision_count: number;
  quality_status: 'PASSED' | 'FAILED';
  current_version_number: number;
  quality_checked_version_number: number;
  persona_version: number;
  test_level: 'L1' | 'L2' | 'L3';
  test_confidence: 'A' | 'B' | 'C' | 'D';
  updated_at: string;
};

export type ContentData = {
  data_state: 'ready' | 'empty';
  persona_initialized: boolean;
  available_projects: Array<{
    id: string;
    title: string;
    test_level: 'L1' | 'L2' | 'L3';
    test_confidence: 'A' | 'B' | 'C' | 'D';
  }>;
  queue: Array<{
    job_id: string;
    project_id: string;
    project_title: string;
    channel: 'X' | 'XIAOHONGSHU';
    status: 'QUEUED' | 'RUNNING' | 'WAITING_APPROVAL' | 'FAILED';
    error_code: string | null;
    error_message: string | null;
    estimated_cost_cny: string;
    actual_cost_cny: string | null;
    evidence_saved: boolean;
    created_at: string;
  }>;
  drafts: ContentDraftItem[];
};

export type ContentVersion = {
  id: string;
  version_number: number;
  kind: 'AI_ORIGINAL' | 'AI_REVISED' | 'USER_EDIT';
  title: string;
  body: string;
  parent_version_id: string | null;
  created_at: string;
};

export type PersonaLearningEvent = {
  id: string;
  diff_data: Record<string, unknown>;
  signal_keys: string[];
  from_version_id: string;
  to_version_id: string;
  created_at: string;
};

export type GeneratedAsset = {
  id: string;
  project_id: string;
  content_draft_id: string;
  content_version_id: string;
  source_version_number: number;
  asset_type: 'SOCIAL_COVER' | 'PROJECT_HEADER';
  provider: string;
  provider_task_id: string | null;
  prompt: string;
  status:
    | 'REQUESTED'
    | 'WAITING_APPROVAL'
    | 'QUEUED'
    | 'SUBMITTING'
    | 'SUBMIT_UNKNOWN'
    | 'RUNNING'
    | 'CANCEL_REQUESTED'
    | 'SUCCEEDED'
    | 'FAILED'
    | 'CANCELLED';
  /** 只有本地永久副本可经受保护 API 预览；内部路径不会下发浏览器。 */
  preview_available: boolean;
  /** 永久副本的尝试次数；临时供应商 URL 不算永久存储。 */
  storage_attempt_count: number;
  storage_error_code: string | null;
  storage_error_message: string | null;
  content_sha256: string | null;
  content_type: string | null;
  size_bytes: number | null;
  estimated_cost_cny: string;
  actual_cost_cny: string | null;
  error_code: string | null;
  error_message: string | null;
  approved_at: string | null;
  submitted_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ContentDraftDetail = ContentDraftItem & {
  body: string;
  quality_report: {
    passed?: boolean;
    issues?: Array<{ issue_type?: string; detail?: string; evidence_key?: string | null }>;
    revision_instructions?: string[];
    [key: string]: unknown;
  };
  original_title: string;
  original_body: string;
  evidence_snapshot: Record<string, unknown>;
  input_snapshot: Record<string, unknown>;
  generation_prompt_version: string;
  quality_prompt_version: string;
  provider: string;
  model: string | null;
  ready_version_number: number | null;
  versions: ContentVersion[];
  learning_events: PersonaLearningEvent[];
  generated_assets: GeneratedAsset[];
};

export type DataResult<T> = {
  state: 'ready' | 'empty' | 'unconfigured' | 'error';
  data: T | null;
  apiBaseUrl: string | null;
};

/**
 * 图片归档的可观测性摘要。
 *
 * 这些数字只表示后端实际查询到的资产数量；对象存储未配置或接口失败时，
 * 前端不会用 0 代替未知状态。status/message 由后端负责给出结论，便于后续
 * 增加状态时保持前端向后兼容。
 */
export type AssetArchiveStatus = {
  pending: number;
  active_lease: number;
  failed_retryable: number;
  exhausted: number;
  archived: number;
  /** 后端状态结论；旧后端暂未返回时，前端按数量摘要显示兼容状态。 */
  status?: string;
  message?: string;
  /** 兼容尚未升级到 status/message 的后端响应。 */
  storage_configured?: boolean;
};

export type SettingsData = {
  asset_archive: AssetArchiveStatus;
  system_health: {
    status: 'HEALTHY' | 'ATTENTION' | 'STOPPED' | 'NOT_STARTED';
    last_activity_at: string | null;
    reason: string;
    sources: { source: string; status: 'HEALTHY' | 'FAILED' | 'NO_DATA'; last_activity_at: string | null }[];
    stuck_jobs: number;
    failed_jobs: number;
    waiting_approval: number;
    pending_review: number;
    today_ai_cost_cny: string;
    telegram_status: 'HEALTHY' | 'ATTENTION' | 'NOT_CONFIGURED' | 'NO_DATA';
  };
  telegram: {
    status: 'CONFIGURED_UNVERIFIED' | 'POLLING_VERIFIED' | 'WEBHOOK_UNVERIFIED' | 'NEEDS_ATTENTION';
    message: string;
    next_step: string | null;
    transport_mode: 'LOCAL_POLLING' | 'WEBHOOK' | 'NONE';
    polling_cursor_present: boolean;
    latest_allowed_update_at: string | null;
    latest_outbox_success_at: string | null;
    latest_outbox_failure_at: string | null;
    webhook_verified: boolean;
    daily_digest_status: 'DISABLED' | 'NOT_CONFIGURED' | 'SCHEDULED' | 'SENT' | 'ATTENTION';
    daily_digest_message: string;
  };
};

function configuredApiBase(): string | null {
  const value = process.env.API_BASE_URL;
  return value ? value.replace(/\/$/, '') : null;
}

async function load<T>(path: string): Promise<DataResult<T>> {
  const apiBaseUrl = configuredApiBase();
  if (!apiBaseUrl) {
    return { state: 'unconfigured', data: null, apiBaseUrl: null };
  }
  try {
    const response = await fetch(`${apiBaseUrl}${path}`, {
      cache: 'no-store',
      signal: AbortSignal.timeout(5000),
      headers: process.env.API_ACCESS_TOKEN
        ? { Authorization: `Bearer ${process.env.API_ACCESS_TOKEN}` }
        : undefined,
    });
    if (!response.ok) {
      return { state: 'error', data: null, apiBaseUrl };
    }
    const data = (await response.json()) as T;
    const items = (data as { items?: unknown[]; top_projects?: unknown[] }).items
      ?? (data as { top_projects?: unknown[] }).top_projects;
    return {
      state: Array.isArray(items) && items.length === 0 ? 'empty' : 'ready',
      data,
      // 浏览器写操作统一经过同源 Server Proxy，真实后端地址和 Token 不下发。
      apiBaseUrl: '/api/backend',
    };
  } catch {
    return { state: 'error', data: null, apiBaseUrl };
  }
}

export function loadProjects(): Promise<DataResult<ProjectListResponse>> {
  return load<ProjectListResponse>('/api/v1/projects?limit=100');
}

export function loadDashboard(): Promise<DataResult<DashboardData>> {
  return load<DashboardData>('/api/v1/dashboard');
}

export async function loadTestLab(): Promise<DataResult<TestLabData>> {
  const result = await load<TestLabData>('/api/v1/test-lab');
  if (result.data?.data_state === 'empty') return { ...result, state: 'empty' };
  return result;
}

export function loadPersona(): Promise<DataResult<PersonaData>> {
  return load<PersonaData>('/api/v1/persona');
}

export async function loadContent(): Promise<DataResult<ContentData>> {
  const result = await load<ContentData>('/api/v1/content');
  if (result.data?.data_state === 'empty') return { ...result, state: 'empty' };
  return result;
}

export function loadSettings(): Promise<DataResult<SettingsData>> {
  return load<SettingsData>('/api/v1/settings');
}
