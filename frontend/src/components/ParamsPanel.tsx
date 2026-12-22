/** Sliders and selects for the decomposition parameters (POST /decompose). */
import { useId } from "react";
import { DEFAULT_PARAMS, type DecomposeParams, type EdgeWeights, type HealthResponse } from "../types/graph";

export type Params = Omit<DecomposeParams, "dataset_id">;

interface Props {
  params: Params;
  onChange: (p: Params) => void;
  onApply: () => void;
  /** No log yet, or a request is running. */
  disabled: boolean;
  /** The graph on screen was made with other parameters. */
  changed: boolean;
  /** LLM status from GET /health; null while unknown. */
  llm: HealthResponse["llm"] | null;
}

export default function ParamsPanel({ params, onChange, onApply, disabled, changed, llm }: Props) {
  const set = <K extends keyof Params>(key: K, value: Params[K]) => onChange({ ...params, [key]: value });
  const setW = (key: keyof EdgeWeights, value: number) => set("weights", { ...params.weights, [key]: value });
  const weightSum = params.weights.directly_follows + params.weights.co_occurrence + params.weights.name_similarity;
  const isDefault = JSON.stringify(params) === JSON.stringify(DEFAULT_PARAMS);

  return (
    <section className="params">
      <div className="heading-row">
        <h2>Parameters</h2>
        {!isDefault && <button className="link" onClick={() => onChange(DEFAULT_PARAMS)}>Reset to defaults</button>}
      </div>

      <fieldset>
        <legend>Filtering</legend>
        <Range label="Activity filter" value={params.activity_threshold} max={0.5} step={0.001} format={pct} onChange={(v) => set("activity_threshold", v)} />
        <Range
          label="Edge filter"
          hint="Hides rare edges, but never the ones that keep an activity connected."
          value={params.edge_threshold}
          max={0.5}
          step={0.001}
          format={pct}
          onChange={(v) => set("edge_threshold", v)}
        />
      </fieldset>

      <fieldset>
        <legend>Clustering</legend>
        <Range label="Max activities per view" value={params.max_cluster_size} min={2} max={20} step={1} format={String} onChange={(v) => set("max_cluster_size", v)} />
        <Range label="Max depth" value={params.max_depth} min={1} max={6} step={1} format={String} onChange={(v) => set("max_depth", v)} />
        <Range
          label="Extra resolution"
          hint="One more value to try when looking for the best split."
          value={params.resolution}
          min={0.1}
          max={5}
          step={0.1}
          format={(v) => v.toFixed(1)}
          onChange={(v) => set("resolution", v)}
        />
        <label className="select-row">
          Algorithm
          <select value={params.algorithm} onChange={(e) => set("algorithm", e.target.value as Params["algorithm"])}>
            <option value="leiden">Leiden</option>
            <option value="louvain">Louvain</option>
          </select>
        </label>
      </fieldset>

      <fieldset>
        <legend>Edge weights</legend>
        <p className="hint">What makes two activities belong together.</p>
        <Range label="Directly-follows" value={params.weights.directly_follows} onChange={(v) => setW("directly_follows", v)} />
        <Range label="Co-occurrence" value={params.weights.co_occurrence} onChange={(v) => setW("co_occurrence", v)} />
        <Range label="Name similarity" value={params.weights.name_similarity} onChange={(v) => setW("name_similarity", v)} />
        {weightSum === 0 && <p className="field-error" role="alert">Set at least one weight above 0.</p>}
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

      <div className="apply">
        <button className={changed ? "btn primary wide" : "btn wide"} disabled={disabled || weightSum === 0} onClick={onApply}>
          Apply
        </button>
        {changed && !disabled && <p className="hint" role="status">The graph still shows the previous parameters.</p>}
      </div>
    </section>
  );
}

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

function Range({
  label, hint, value, onChange, min = 0, max = 1, step = 0.05, format = (v: number) => v.toFixed(2),
}: {
  label: string; hint?: string; value: number; onChange: (v: number) => void; min?: number; max?: number; step?: number; format?: (v: number) => string;
}) {
  const id = useId();
  return (
    <div className="range">
      <label>
        <span className="range-label">{label}<b>{format(value)}</b></span>
        <input
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          aria-valuetext={format(value)}
          aria-describedby={hint ? id : undefined}
          onChange={(e) => onChange(Number(e.target.value))}
        />
      </label>
      {hint && <p id={id} className="hint">{hint}</p>}
    </div>
  );
}
