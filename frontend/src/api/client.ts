/** Thin typed wrapper around the backend REST API. */
import type { DecomposeParams, HealthResponse, MetricsResponse, ProcessGraph, UploadResponse } from "../types/graph";

const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

async function handle<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new Error(`${resp.status}: ${detail}`);
  }
  return resp.json() as Promise<T>;
}

export async function uploadLog(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  return handle(await fetch(`${API_URL}/upload`, { method: "POST", body: form }));
}

export async function decompose(params: DecomposeParams): Promise<ProcessGraph> {
  return handle(
    await fetch(`${API_URL}/decompose`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    }),
  );
}

export async function getMetrics(datasetId: string): Promise<MetricsResponse> {
  return handle(await fetch(`${API_URL}/metrics/${encodeURIComponent(datasetId)}`));
}

export async function getHealth(): Promise<HealthResponse> {
  return handle(await fetch(`${API_URL}/health`));
}
