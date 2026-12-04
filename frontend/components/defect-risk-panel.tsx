"use client";

import { useEffect, useRef, useState } from "react";

const api = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") + "/api";
const names: Record<string, string> = { random_forest: "Random Forest", adaboost: "AdaBoost", ensemble: "RF + AdaBoost", majority_clean: "Always clean" };
const metrics = { accuracy: "Accuracy", precision: "Precision", recall: "Recall", f1: "F1",
  balanced_accuracy: "Balanced accuracy", mcc: "Matthews correlation", roc_auc: "ROC-AUC", pr_auc: "PR-AUC (average precision)" } as const;
type Metric = keyof typeof metrics;
type Result = Partial<Record<Metric, number>> & {
  confusion_matrix: number[][]; feature_importance: Record<string, number>; threshold?: number; weighting?: string;
  fixed_0_5?: Record<Metric, number> & { confusion_matrix: number[][] };
  calibration?: { method: string; final_comparison: { raw_brier: number; adjusted_brier: number; raw_ece: number; adjusted_ece: number } };
};
type Fold = { rows: number; positives: number; projects: string[]; date_start: number; date_end: number };
type StudyPoint = { condition: string; rows: number; primary_rows: number; validation: Record<Metric, number> | null };
type Study = {
  version: string; active_version: string; active_utilization: Record<string, number>; total_primary: number;
  external_rows: number; unused_primary: number; folds: Record<string, { rows: number; projects: string[] }>;
  baseline: Record<Metric, number>;
  models: Record<string, { curve: StudyPoint[]; test: Record<string, Record<Metric, number>>; eligibility: Record<string, boolean> }>;
};
type Evaluation = {
  status: string; reason?: string; version: string; models: Record<string, Result>;
  same_holdout_baselines?: Record<string, Partial<Record<Metric, number>>>;
  same_holdout_baseline_label?: string;
  original_evaluation?: { test_rows: number; models: Record<string, Partial<Record<Metric, number>>> };
  previous_evaluation?: { version: string; test_rows: number; models: Record<string, Partial<Record<Metric, number>>> };
  dataset_study?: Study;
  deployment?: { study_version: string; external_fit_rows: number };
  dataset: { title: string; author: string; url: string; license: string; release: string; label: string; rows: number; projects: number };
  features: Record<string, string>; split: { method: string; embargo_days: number; train: Fold; calibration?: Fold; validation?: Fold; test: Fold };
};
type Ranking = {
  status: string; reason?: string; head: string; version: string; skipped_commits: number;
  features?: Record<string, string>; model_evaluation?: Record<string, Result>;
  dataset_study?: Study;
  active_model_version?: string;
  deployment?: { study_version: string };
  rankings: Record<string, { sha: string; score: number; features: Record<string, number> }[]>;
};
type Repository = { id: string; name: string | null; kind: string; status: string; snapshot: string };
const field = "glass px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const date = (seconds: number) => new Date(seconds * 1000).toISOString().slice(0, 10);

function useData<T>(path: string | null) {
  const [result, setResult] = useState<{ path: string; value?: T; error?: string }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    fetch(api + path, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(`Request failed (${response.status})`);
      return response.json() as Promise<T>;
    }).then(value => setResult({ path, value })).catch(error => {
      if (!controller.signal.aborted) setResult({ path, error: error.message });
    });
    return () => controller.abort();
  }, [path]);
  return result?.path === path ? result : undefined;
}

function Bar({ label, value, min = 0 }: { label: string; value: number | undefined; min?: number }) {
  if (value === undefined) return <p className="muted text-sm">{label} · unavailable for this evaluation</p>;
  return <div className="space-y-1 text-sm">
    <div className="flex justify-between gap-2"><span>{label}</span><span>{value.toFixed(3)}</span></div>
    <meter className="h-3 w-full accent-violet-500" aria-label={label} min={min} max={1} value={value} />
  </div>;
}

const cohorts: Record<string, string> = { matched_size: "Active-sized refit", full_primary: "Expanded primary", plus_apachejit: "Primary + ApacheJIT" };

function DatasetStudy({ study, model, metric }: { study: Study; model: string; metric: Metric }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const result = study.models[model];
  const points = result?.curve;
  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!context || !element || !points?.length) return;
    const { width, height } = element;
    const usable = points.filter(point => point.validation);
    const lowX = points[0].rows;
    const highX = points[points.length - 1].rows;
    const minY = metric === "mcc" ? -1 : 0;
    const x = (rows: number) => 54 + (width - 94) * (rows - lowX) / Math.max(1, highX - lowX);
    const y = (score: number) => height - 44 - (height - 70) * (score - minY) / (1 - minY);
    context.clearRect(0, 0, width, height);
    context.lineWidth = 1;
    const color = getComputedStyle(element).color;
    context.font = "12px system-ui";
    context.fillStyle = color;
    context.strokeStyle = color;
    [minY, (minY + 1) / 2, 1].forEach(tick => {
      context.globalAlpha = .25;
      context.beginPath(); context.moveTo(49, y(tick)); context.lineTo(width - 20, y(tick)); context.stroke();
      context.globalAlpha = 1;
      context.fillText(tick.toFixed(1), 18, y(tick) + 4);
    });
    context.fillText(lowX.toLocaleString(), 46, height - 20);
    context.textAlign = "right";
    context.fillText(highX.toLocaleString(), width - 23, height - 20);
    context.textAlign = "left";
    context.strokeStyle = "#a78bfa";
    context.lineWidth = 3;
    context.beginPath();
    usable.forEach((point, index) => {
      const location = [x(point.rows), y(point.validation![metric])] as const;
      if (index === 0) context.moveTo(...location); else context.lineTo(...location);
    });
    context.stroke();
    usable.forEach(point => {
      context.fillStyle = point.condition === "plus_apachejit" ? "#22d3ee" : "#a78bfa";
      context.beginPath(); context.arc(x(point.rows), y(point.validation![metric]), 5, 0, 2 * Math.PI); context.fill();
    });
  }, [points, metric]);
  if (!result) return null;
  const used = Object.values(study.active_utilization).reduce((sum, count) => sum + count, 0);
  return <section className="space-y-3 border-t border-current/10 pt-4">
    <h3 className="font-medium">Dataset utilization and learning curve</h3>
    <p className="muted text-sm">The pre-study fit used {study.active_utilization.train.toLocaleString()} of {study.total_primary.toLocaleString()} primary rows
      {" "}({(100 * study.active_utilization.train / study.total_primary).toFixed(2)}%). {(study.total_primary - used).toLocaleString()} rows were outside all active folds.</p>
    <p className="muted text-sm">{study.folds.train.rows.toLocaleString()} eligible primary fit rows · {study.external_rows.toLocaleString()} external rows ·
      {" "}{study.folds.test.rows.toLocaleString()} test commits. Study {study.version} used {study.active_version} as its reference recipe.</p>
    <p className="muted text-sm">Fresh-test always-clean baseline · {(100 * study.baseline.accuracy).toFixed(2)}% accuracy · zero defect recall.
      {" "}{Object.values(result.eligibility).some(Boolean) ? "A candidate met the validation replacement criteria." : "Expansion fell short of the validation replacement criteria."}</p>
    <canvas ref={canvas} width={640} height={205} className="w-full max-w-3xl"
      aria-label={`${names[model]} validation learning curve for ${metrics[metric]}. Values follow in the table.`} role="img" />
    <div className="overflow-x-auto">
      <table className="w-full max-w-3xl text-left text-sm">
        <thead><tr><th scope="col">Fit condition</th><th scope="col">Rows</th><th scope="col">Validation {metrics[metric]}</th><th scope="col">Fresh test {metrics[metric]}</th></tr></thead>
        <tbody>{result.curve.map(point => <tr key={point.condition}>
          <th scope="row">{cohorts[point.condition] ?? "Primary subset"}</th>
          <td>{point.rows.toLocaleString()}</td><td>{point.validation?.[metric]?.toFixed(4) ?? "Unavailable"}</td>
          <td>{result.test[point.condition]?.[metric]?.toFixed(4) ?? "—"}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </section>;
}

export function DefectRiskResearch() {
  const result = useData<Evaluation>("/defect-risk/evaluation");
  const [metric, setMetric] = useState<Metric>("roc_auc");
  const [model, setModel] = useState("random_forest");
  const data = result?.value;
  return <section className="glass space-y-4 p-4 sm:p-6">
    <h2 className="text-lg font-semibold">Commit defect-risk model comparison</h2>
    {!data ? <p role={result?.error ? "alert" : "status"}>{result?.error ?? "Loading model evaluation…"}</p>
      : data.status !== "AVAILABLE" ? <p>{data.reason}</p> : <>
        <p className="muted text-sm">Both models use the same held-out repositories and time window. Labels are heuristic SZZ outcomes.</p>
        {data.deployment && <p className="muted text-sm">
          Active models use {data.deployment.external_fit_rows.toLocaleString()} ApacheJIT rows from study {data.deployment.study_version}.
          {" "}The validation replacement rule was unmet. The always-clean baseline reached {((data.same_holdout_baselines?.majority_clean?.accuracy ?? 0) * 100).toFixed(2)}% accuracy with zero recall.
        </p>}
        <label className="grid max-w-xs gap-1 text-sm">Comparison metric
          <select className={field} value={metric} onChange={event => setMetric(event.target.value as Metric)}>
            {Object.entries(metrics).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
          </select>
        </label>
        {Object.entries(data.models).map(([key, value]) => <Bar key={key} label={names[key] ?? key} value={value[metric]} min={metric === "mcc" ? -1 : 0} />)}
        {data.same_holdout_baselines && <details className="space-y-2">
          <summary className="cursor-pointer text-sm font-medium">Baselines on this holdout</summary>
          {Object.entries(data.same_holdout_baselines).map(([key, value]) => <Bar key={key}
            label={key === "majority_clean" ? names[key] : `${names[key]} · ${data.same_holdout_baseline_label ?? "three features, fixed threshold"}`}
            value={value[metric]} min={metric === "mcc" ? -1 : 0} />)}
        </details>}
        {data.original_evaluation && <details className="space-y-2">
          <summary className="cursor-pointer text-sm font-medium">Original results on the earlier holdout</summary>
          <p className="muted text-sm">{data.original_evaluation.test_rows.toLocaleString()} commits on a different split</p>
          {Object.entries(data.original_evaluation.models).map(([key, value]) =>
            <Bar key={key} label={names[key]} value={value[metric]} min={metric === "mcc" ? -1 : 0} />)}
        </details>}
        {data.previous_evaluation && <details className="space-y-2">
          <summary className="cursor-pointer text-sm font-medium">Previous tuning run</summary>
          <p className="muted text-sm">{data.previous_evaluation.test_rows.toLocaleString()} commits on the previous holdout</p>
          {Object.entries(data.previous_evaluation.models).map(([key, value]) =>
            <Bar key={key} label={names[key]} value={value[metric]} min={metric === "mcc" ? -1 : 0} />)}
        </details>}
        <label className="grid max-w-xs gap-1 text-sm">Model details
          <select className={field} value={model} onChange={event => setModel(event.target.value)}>
            {Object.keys(data.models).map(key => <option key={key} value={key}>{names[key] ?? key}</option>)}
          </select>
        </label>
        {data.models[model] && <>
          <h3 className="font-medium">Confusion matrix at score threshold {(data.models[model].threshold ?? .5).toFixed(3)}</h3>
          {data.models[model].weighting && <p className="muted text-sm">Training weights · {data.models[model].weighting}</p>}
          <table className="w-full max-w-lg text-left text-sm">
            <thead><tr><th scope="col">Observed</th><th scope="col">Predicted clean</th><th scope="col">Predicted inducing</th></tr></thead>
            <tbody>{data.models[model].confusion_matrix.map((row, index) =>
              <tr key={index}><th scope="row">{index ? "Inducing" : "Clean"}</th><td>{row[0]}</td><td>{row[1]}</td></tr>)}</tbody>
          </table>
          {data.models[model].fixed_0_5 && <details className="space-y-2">
            <summary className="cursor-pointer text-sm font-medium">Same model at the fixed 0.5 threshold</summary>
            <p className="muted text-sm">This operating point illustrates the accuracy and recall tradeoff.</p>
            {Object.entries(metrics).map(([key, label]) => <Bar key={key} label={label}
              value={data.models[model].fixed_0_5?.[key as Metric]} min={key === "mcc" ? -1 : 0} />)}
          </details>}
          {data.models[model].calibration && <details className="space-y-2">
            <summary className="cursor-pointer text-sm font-medium">Holdout calibration comparison</summary>
            <p className="muted text-sm">Selected on validation · {data.models[model].calibration?.method === "raw" ? "Raw score" : "Prior-odds adjustment"}</p>
            {Object.entries(data.models[model].calibration?.final_comparison ?? {}).map(([key, value]) =>
              <Bar key={key} label={key.replaceAll("_", " ")} value={value} />)}
          </details>}
          {Object.keys(data.models[model].feature_importance).length > 0 && <h3 className="font-medium">Model feature importance</h3>}
          {Object.entries(data.models[model].feature_importance).map(([key, value]) =>
            <Bar key={key} label={data.features[key] ?? key} value={value} />)}
        </>}
        <details className="space-y-2 text-sm">
          <summary className="cursor-pointer font-medium">Dataset and evaluation split</summary>
          <p>{data.dataset.title} · {data.dataset.author} · {data.dataset.release} · {data.dataset.license}</p>
          <p>{data.dataset.rows.toLocaleString()} commits across {data.dataset.projects} repositories · {data.dataset.label}</p>
          <p>{data.split.method} · {data.split.embargo_days}-day embargo · model version {data.version}</p>
          {(["train", "calibration", "validation", "test"] as const).map(name => {
            const fold = data.split[name];
            return fold && <p key={name}>{name === "train" ? "Training" : name === "calibration" ? "Calibration" : name === "validation" ? "Validation" : "Held out"} · {fold.rows.toLocaleString()} commits ·
              {" "}{fold.positives.toLocaleString()} inducing · {fold.projects.length} projects · {date(fold.date_start)} to {date(fold.date_end)}</p>;
          })}
          <a className="underline" href={data.dataset.url}>Dataset source</a>
        </details>
        {data.dataset_study && <DatasetStudy study={data.dataset_study} model={model} metric={metric} />}
      </>}
  </section>;
}

export function DefectRiskQuality() {
  const repositories = useData<Repository[]>("/repositories/imports");
  const folders = repositories?.value?.filter(row => row.status === "completed" && row.kind === "folder") ?? [];
  const [selected, setSelected] = useState("");
  const [model, setModel] = useState("random_forest");
  const id = selected || folders[0]?.id;
  const result = useData<Ranking>(id ? `/defect-risk/repositories/${id}` : null);
  const data = result?.value;
  return <section className="glass space-y-4 p-4 sm:p-6">
    <h2 className="text-lg font-semibold">Commit defect-risk rankings</h2>
    <p className="muted text-sm">Ranking scores from Git changes against heuristic defect labels. Review candidates as predictions.</p>
    {repositories?.error && <p role="alert">{repositories.error}</p>}
    {!repositories && <p role="status">Loading local folder imports…</p>}
    {folders.length > 0 ? <label className="grid max-w-md gap-1 text-sm">Local folder import
      <select className={field} value={id} onChange={event => setSelected(event.target.value)}>
        {folders.map(row => <option key={row.id} value={row.id}>{row.name ?? "Local folder"} · {row.snapshot.slice(0, 12)}</option>)}
      </select>
    </label> : repositories?.value && <p>Commit rankings require a scored local Git checkout and its folder import.</p>}
    {id && !data && <p role={result?.error ? "alert" : "status"}>{result?.error ?? "Loading rankings…"}</p>}
    {data?.dataset_study && <p className="muted text-sm">
      Dataset study {data.dataset_study.version} is available in Research.
      {" "}Active model version {data.active_model_version ?? data.dataset_study.active_version}.
    </p>}
    {data && (data.status !== "AVAILABLE" ? <p>{data.reason}</p> : <>
      <p className="muted break-all text-sm">Scored Git HEAD {data.head} · model {data.version} · {data.skipped_commits} commits skipped</p>
      <label className="grid max-w-xs gap-1 text-sm">Ranking model
        <select className={field} value={model} onChange={event => setModel(event.target.value)}>
          {Object.keys(data.rankings).map(key => <option key={key} value={key}>{names[key] ?? key}</option>)}
        </select>
      </label>
      {data.model_evaluation?.[model]?.threshold !== undefined && <p className="muted text-sm">
        Validation-selected decision threshold {data.model_evaluation[model].threshold?.toFixed(3)}
        {data.model_evaluation[model].calibration?.method === "prevalence_odds" ? " · Prior-odds adjusted score" : " · Uncalibrated score"}
      </p>}
      {!!Object.keys(data.model_evaluation?.[model]?.feature_importance ?? {}).length && <details className="space-y-2">
        <summary className="cursor-pointer text-sm font-medium">Model feature importance</summary>
        {Object.entries(data.model_evaluation?.[model]?.feature_importance ?? {}).map(([key, value]) =>
          <Bar key={key} label={data.features?.[key] ?? key} value={value} />)}
      </details>}
      <ol className="max-h-96 space-y-2 overflow-auto">
        {data.rankings[model]?.map(item => <li className="glass grid gap-1 p-3 text-sm sm:grid-cols-2" key={item.sha}>
          <details className="min-w-0 break-all">
            <summary className="cursor-pointer font-mono">{item.sha.slice(0, 12)}</summary>
            <p>{item.sha}</p>
            <dl>{Object.entries(item.features).map(([name, value]) => <div className="flex justify-between gap-2" key={name}>
              <dt>{data.features?.[name] ?? name}</dt><dd>{Number(value.toFixed(3))}</dd>
            </div>)}</dl>
          </details>
          <Bar label="Risk score" value={item.score} />
        </li>)}
      </ol>
    </>)}
  </section>;
}
