/** Typed client for the Portfolio Finder backend. */

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

function describe(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const message = String(d.msg ?? "invalid value");
        const field = Array.isArray(d.loc) ? d.loc.slice(1).join(" ").replaceAll("_", " ") : "";
        if (!field) return message;
        const label = field.charAt(0).toUpperCase() + field.slice(1);
        // Our own validators phrase the message to follow the field name.
        return message.startsWith("Value error, ") ? `${label} ${message.slice(13)}` : `${label}: ${message}`;
      })
      .join("; ");
  }
  return `Request failed (HTTP ${status})`;
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const headers = new Headers(init?.headers);
  let body = init?.body;
  if (init?.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(`Cannot reach the backend at ${API_URL}. Is it running?`, 0);
  }
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(describe(detail, response.status), response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const fetcher = <T,>(path: string) => api<T>(path);

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}

export function toQuery(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => search.append(key, String(v)));
    else search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

// ---- Types -----------------------------------------------------------------

export type JobStatus = "pending" | "running" | "paused" | "stopped" | "completed" | "failed";

export interface Progress {
  job_id: number;
  status: JobStatus;
  phase: "discovering" | "scraping" | "done";
  current_query: string | null;
  current_sites: string[];
  queries_total: number;
  query_index: number;
  discovered: number;
  processed: number;
  succeeded: number;
  failed: number;
  skipped: number;
  remaining: number;
  valid: number;
  duplicates: number;
  filtered: number;
  percent: number;
  elapsed_seconds: number;
  error: string | null;
}

export interface Criteria {
  titles: string[];
  keywords: string[];
  skills: string[];
  countries: string[];
  state: string | null;
  city: string | null;
  min_years_experience: number | null;
  portfolio_types: string[];
  website_domain: string | null;
  max_results: number;
  auto_continue: boolean;
  required_fields: string[];
  excluded_keywords: string[];
  excluded_domains: string[];
  min_score: number | null;
  provider: string | null;
}

export interface Job {
  id: number;
  name: string;
  source: "search" | "import";
  status: JobStatus;
  provider: string | null;
  criteria: Partial<Criteria> & { url_count?: number };
  queries: string[];
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  can_continue: boolean;
  progress: Progress;
}

export interface LogEntry {
  id: number;
  ts: string;
  level: "info" | "success" | "warning" | "error";
  message: string;
}

export interface SiteRow {
  id: number;
  url: string;
  title: string | null;
  status: "queued" | "processing" | "done" | "failed" | "skipped";
  error: string | null;
  http_status: number | null;
  attempts: number;
  portfolio_id: number | null;
  updated_at: string;
}

export interface Project {
  name: string;
  description: string | null;
  url: string | null;
}

export interface ScoreComponent {
  score: number;
  max: number;
  note: string;
}

export interface Portfolio {
  id: number;
  job_id: number | null;
  portfolio_url: string;
  full_name: string | null;
  professional_title: string | null;
  matched_role: string | null;
  country: string | null;
  location: string | null;
  skills: string[];
  years_experience: number | null;
  github: string | null;
  linkedin: string | null;
  contact_page: string | null;
  business_email: string | null;
  business_phone: string | null;
  resume_url: string | null;
  website_status: "active" | "unavailable";
  match_score: number;
  score_label: string | null;
  is_portfolio: boolean;
  favorite: boolean;
  source_url: string | null;
  scraped_at: string;
  project_count: number;
}

export interface PortfolioDetail extends Portfolio {
  experience: string | null;
  education: string[];
  projects: Project[];
  score_breakdown: {
    label?: string;
    components?: Record<string, ScoreComponent>;
    penalties?: { points: number; reason: string }[];
    missing_required?: string[];
  };
  sources: Record<string, string>;
  /** Fields corrected by hand; a re-scrape keeps them. */
  edited_fields: string[];
  pages_scraped: { url: string; kind: string }[];
  rendered_with: string | null;
  extraction_method: string;
}

export interface PortfolioPage {
  total: number;
  page: number;
  page_size: number;
  pages: number;
  items: Portfolio[];
}

export interface PortfolioFilters {
  q?: string;
  countries?: string[];
  roles?: string[];
  skills?: string[];
  location?: string;
  min_score?: number;
  max_score?: number;
  favorite?: boolean;
  validity?: "all" | "valid" | "rejected";
  website_status?: "active" | "unavailable";
  job_id?: number;
  has_email?: boolean;
  has_phone?: boolean;
  has_github?: boolean;
  has_linkedin?: boolean;
  has_resume?: boolean;
}

export interface Facets {
  countries: { value: string; count: number }[];
  skills: { value: string; count: number }[];
  roles: { value: string; count: number }[];
  jobs: { value: number; label: string }[];
}

export interface Stats {
  totals: {
    discovered: number;
    scraped: number;
    valid_portfolios: number;
    rejected: number;
    duplicates: number;
    failed: number;
    average_score: number | null;
    saved: number;
    jobs: number;
  };
  by_country: { label: string; count: number }[];
  by_role: { label: string; count: number }[];
  score_distribution: { label: string; count: number }[];
  timeline: { date: string; count: number }[];
  recent_jobs: Job[];
}

export interface Options {
  countries: string[];
  skills: string[];
  roles: string[];
  portfolio_types: { value: string; label: string }[];
  required_fields: string[];
  providers: { value: string; label: string; requires_key: boolean }[];
}

export interface SecretState {
  configured: boolean;
  hint: string | null;
  source: "database" | "environment" | null;
}

export interface Settings {
  search_provider: string;
  max_results: number;
  max_concurrency: number;
  request_delay: number;
  request_timeout: number;
  retry_limit: number;
  min_score: number;
  excluded_domains: string[];
  max_pages_per_site: number;
  use_browser: boolean;
  collect_phone: boolean;
  ai_enabled: boolean;
  ai_model: string;
  secrets: Record<"brave_api_key" | "serper_api_key" | "github_api_key" | "anthropic_api_key", SecretState>;
  database: { dialect: string; url: string };
}

export interface ImportReview {
  files: { name: string; urls: number; error: string | null }[];
  items: { url: string; site_key: string | null; status: "new" | "existing" | "excluded"; reason: string | null }[];
  counts: { found: number; new: number; existing: number; excluded: number; duplicates_removed: number };
}

// ---- Export ----------------------------------------------------------------

export type ExportFormat = "xlsx" | "csv" | "json" | "txt";

export async function downloadExport(payload: {
  format: ExportFormat;
  scope: "all" | "filtered" | "selected";
  ids?: number[];
  filters?: PortfolioFilters;
  sort?: string;
  order?: "asc" | "desc";
}): Promise<number> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new ApiError(`Cannot reach the backend at ${API_URL}. Is it running?`, 0);
  }
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(describe(detail, response.status), response.status);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? `portfolios.${payload.format}`;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  return Number(response.headers.get("X-Export-Count") ?? 0);
}
