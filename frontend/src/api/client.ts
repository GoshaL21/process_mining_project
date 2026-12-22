/** Thin typed wrapper around the backend REST API. */
import type {
  ColumnMapping,
  ColumnRequest,
  DecomposeParams,
  HealthResponse,
  MetricsResponse,
  ProcessGraph,
  UploadResponse,
} from "../types/graph";

const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** The CSV was read, but the user has to say which columns to use. */
export class ColumnsRequiredError extends Error {
  constructor(readonly request: ColumnRequest) {
    super(request.message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error(`Cannot reach the backend at ${API_URL}. Check that it is running, then try again.`);
  }
  if (resp.ok) return resp.json() as Promise<T>;

  const detail = (await resp.json().catch(() => null))?.detail;
  if (detail?.code === "columns_required") throw new ColumnsRequiredError(detail as ColumnRequest);
  if (typeof detail === "string") throw new Error(detail);
  throw new Error(`The backend answered with an error (${resp.status} ${resp.statusText}). ${detail ? JSON.stringify(detail) : ""}`.trim());
}

/** Upload a log. `columns` overrides the automatic column detection (CSV only). */
export async function uploadLog(file: File, columns?: ColumnMapping): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  if (columns) {
    form.append("case_column", columns.case_id);
    form.append("activity_column", columns.activity);
    form.append("timestamp_column", columns.timestamp ?? "");
  }
  return call("/upload", { method: "POST", body: form });
}

export async function decompose(params: DecomposeParams): Promise<ProcessGraph> {
  return call("/decompose", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

export async function getMetrics(datasetId: string): Promise<MetricsResponse> {
  return call(`/metrics/${encodeURIComponent(datasetId)}`);
}

export async function getHealth(): Promise<HealthResponse> {
  return call("/health");
}
