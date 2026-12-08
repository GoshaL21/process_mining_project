/** Sliders and selects for the decomposition parameters (POST /decompose). */
import type { DecomposeParams, EdgeWeights, HealthResponse } from "../types/graph";

export type Params = Omit<DecomposeParams, "dataset_id">;

interface Props {
  params: Params;
  onChange: (p: Params) => void;
  onApply: () => void;
  disabled: boolean;
  /** LLM status from GET /health; null while unknown. */
  llm: HealthResponse["llm"] | null;
}

export default function ParamsPanel({ params, onChange, onApply, disabled, llm }: Props) {
  const set = <K extends keyof Params>(key: K, value: Params[K]) => onChange({ ...params, [key]: value });
  const setW = (key: keyof EdgeWeights, value: number) => set("weights", { ...params.weights, [key]: value });
  const weightSum = params.weights.directly_follows + params.weights.co_occurrence + params.weights.name_similarity;

  return (
    <section>
      <h3>2. Parameters</h3>
      <fieldset>
        <legend>Edge weights</legend>
        <Range label="Directly-follows" value={params.weights.directly_follows} onChange={(v) => setW("directly_follows", v)} />
        <Range label="Co-occurrence" value={params.weights.co_occurrence} onChange={(v) => setW("co_occurrence", v)} />
        <Range label="Name similarity" value={params.weights.name_similarity} onChange={(v) => setW("name_similarity", v)} />
        {weightSum === 0 && <p className="error">At least one weight must be &gt; 0.</p>}
      </fieldset>
      <fieldset>
        <legend>Clustering</legend>
        <Range label="Max activities per view" value={params.max_cluster_size} min={2} max={20} step={1} format={String} onChange={(v) => set("max_cluster_size", v)} />
        <Range label="Max depth" value={params.max_depth} min={1} max={6} step={1} format={String} onChange={(v) => set("max_depth", v)} />
        <Range label="Extra resolution" value={params.resolution} min={0.1} max={5} step={0.1} format={(v) => v.toFixed(1)} onChange={(v) => set("resolution", v)} />
        <label>
          Algorithm
          <select value={params.algorithm} onChange={(e) => set("algorithm", e.target.value as Params["algorithm"])}>
            <option value="leiden">Leiden</option>
            <option value="louvain">Louvain</option>
          </select>
        </label>
      </fieldset>
      <fieldset>
        <legend>Naming</legend>
        <label className="checkbox">
          <input
            type="checkbox"
            data-testid="llm-toggle"
            checked={params.llm_naming}
            onChange={(e) => set("llm_naming", e.target.checked)}
          />
          LLM names <span className="llm-badge">✦ LLM</span>
        </label>
        <p className="hint">
          {llm === null
            ? "Checking LLM status…"
            : llm.configured
              ? `Model: ${llm.model}. Names only; the clustering is unchanged.`
              : "No API key on the server: cached names are used where available, otherwise fallback names."}
        </p>
      </fieldset>
      <fieldset>
        <legend>Filtering</legend>
        <Range label="Activity filter" value={params.activity_threshold} max={0.5} step={0.001} format={pct} onChange={(v) => set("activity_threshold", v)} />
        <Range label="Edge filter" value={params.edge_threshold} max={0.5} step={0.001} format={pct} onChange={(v) => set("edge_threshold", v)} />
      </fieldset>
      <button disabled={disabled || weightSum === 0} onClick={onApply}>
        Apply
      </button>
    </section>
  );
}

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

function Range({
  label, value, onChange, min = 0, max = 1, step = 0.05, format = (v: number) => v.toFixed(2),
}: {
  label: string; value: number; onChange: (v: number) => void; min?: number; max?: number; step?: number; format?: (v: number) => string;
}) {
  return (
    <label>
      <span className="range-label">{label}<b>{format(value)}</b></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}
