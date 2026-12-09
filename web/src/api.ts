/* The only place that talks to Python.
 *
 * Nothing in this front end recomputes a model quantity -- it asks for one.
 * The hook below debounces, aborts superseded requests and keeps the last good
 * response on screen while a new one is in flight, so dragging a slider gives
 * a sliding chart rather than a flashing one.
 */

import { useEffect, useRef, useState } from "react";

export type Tier = "measured" | "derived" | "fitted" | "judgement";

export interface ParamSpec {
  key: string;
  label: string;
  lo: number;
  hi: number;
  step: number;
  default: number;
  unit: string;
  tier: Tier;
  group: string;
  note: string;
  views: string[];
  decimals: number;
}

export interface Schema {
  params: ParamSpec[];
  archetypes: Record<string, number>;
  csa_uncollateralised: number;
}

export type Vals = Record<string, number>;

export async function getSchema(): Promise<Schema> {
  const r = await fetch("/api/schema");
  if (!r.ok) throw new Error(`schema: HTTP ${r.status}`);
  return r.json();
}

async function post<T>(route: string, body: Vals, signal: AbortSignal): Promise<T> {
  const r = await fetch(route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) throw new Error(`${route}: HTTP ${r.status}`);
  return r.json();
}

/** A POST you fire yourself, for an action rather than a subscription. */
export async function postJSON<T>(route: string, body: Vals): Promise<T> {
  const r = await fetch(route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${route}: HTTP ${r.status}`);
  return r.json() as Promise<T>;
}

export interface Result<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

/** Debounced POST of the whole parameter vector to one endpoint.
 *
 * `delay` is the only knob and it is set per route by how expensive the route
 * is: the cheap ones fire while the handle is still moving, the swing lattice
 * waits until it stops.  It is the same trade the Dash version made with
 * `updatemode="drag"` versus `"mouseup"`.
 *
 * `nonce` is a dependency and nothing else: bumping it re-asks the same
 * question with the same body.  The markets tab needs that, because its answer
 * can change without any parameter moving -- there, the book does the moving.
 */
export function useEndpoint<T>(route: string, vals: Vals, delay = 90,
                               nonce = 0): Result<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const body = JSON.stringify(vals);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const t = setTimeout(() => {
      abort.current?.abort();
      const ac = new AbortController();
      abort.current = ac;
      post<T>(route, JSON.parse(body) as Vals, ac.signal)
        .then((d) => {
          if (cancelled) return;
          setData(d);
          setError(null);
          setLoading(false);
        })
        .catch((e: unknown) => {
          if (cancelled || (e instanceof DOMException && e.name === "AbortError")) return;
          setError(e instanceof Error ? e.message : String(e));
          setLoading(false);
        });
    }, delay);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [route, body, delay, nonce]);

  return { data, loading, error };
}

/* ----------------------------------------------------------- payload types */

export type Arr = (number | null)[];

export interface Core {
  ms: number;
  cache: { solve_hits: number; solve_total: number; solve_rate: number;
    uq_hits: number; uq_total: number };
  years: number[];
  curve: Record<"forward" | "expected" | "cost_floor" | "cash_floor" |
    "self_build" | "log_vol" | "premium", Arr>;
  bands: Record<"p05" | "p25" | "p50" | "p75" | "p95", Arr>;
  eq: Record<"price" | "utilisation" | "capacity" | "demand", Arr>;
  cost: {
    lcoc: number; cash: number;
    components: Record<string, number>;
    sensitivity: { label: string; low: number; high: number; base: number;
      span: number }[];
  };
  shape: Record<string, number>;
  violations: boolean[];
  strip: { t1: number; t2: number; mid: number };
  head: Record<string, number>;
}

export interface Sweep {
  ms: number;
  current_cap: number;
  rows: { cap: number; f_1y: number; f_3y: number; util: number;
    current: boolean }[];
}

export interface Quote {
  ms: number;
  window: { t1: number; t2: number };
  quote: {
    mid: number; bid: number; offer: number; spread: number; spread_pct: number;
    notional_usd: number; notional_hours: number; limit_use: number;
    size_ratio: number; cvar_sell: number; cvar_buy: number;
    parts: { name: string; offer: number; bid: number; source: string }[];
  };
  ladder: { sizes: number[]; bid: number[]; offer: number[] };
  pnl: { hist: { edges: number[]; counts: number[] }; var: number;
    tail_pct: number };
  credit: {
    cva_sell: number; cva_ind: number; ratio: number; cva_buy: number;
    ratio_buy: number; cum_pd: number; epe: number; peak_pfe975: number;
    spread_bp: number; wrong_way: number; collateralised: boolean;
    profile: { dates: number[]; ee: Arr; pfe95: Arr; pfe975: Arr };
    sweep: { b: number[]; cva: Arr; ratio: Arr };
    archetypes: { name: string; hazard: number; cva: number;
      spread_bp: number }[];
  };
  reserve: { sd: number; p05: number; p95: number; mid: number };
}

export interface Structured {
  ms: number;
  strike: number; swing: number; intrinsic: number; forward_equivalent: number;
  optionality: number; opt_share: number; n_decisions: number;
  n_levels: number; quantum: number; q_min: number; q_max: number;
  total_min: number;
  decision_years: number[]; policy_mean: Arr; intrinsic_schedule: Arr;
  value_hist: { edges: number[]; counts: number[] };
  flex: { q_max: number[]; value: Arr; optionality: Arr; intrinsic: Arr };
  window: { t1: number; t2: number };
}

export interface Risk {
  ms: number;
  cache: Core["cache"];
  years: number[];
  n_draws: number;
  fan: { median: Arr; q05: Arr; q95: Arr; base: Arr; sample: Arr[] };
  variance: { stochastic: Arr; parameter: Arr; share: Arr };
  share_at: { "3m": number; "1y": number; "3y": number };
  attribution: { names: string[]; beta: number[]; share: number[]; r2: number };
  reserve: { mid: number; sd: number; reserve: number; p05: number;
    p95: number; rel: number; z: number };
  strips: { edges: number[]; counts: number[] };
  window: { t1: number; t2: number };
  prior_width: number;
}

export interface ImpliedLadder {
  label: string;
  month: string;
  t1: number; t2: number; tmid: number;
  n_rungs: number; liquidity: number; volume: number;
  strikes: number[];
  market_surv: Arr;
  model_surv: Arr;
  market: { mean: number; median: number; sigma: number; q05: number;
    q25: number; q75: number; q95: number; mean_bid: number; mean_ask: number;
    assumed_share: number };
  model: { mean: number; median: number; sigma: number; q05: number;
    q25: number; q75: number; q95: number };
  forward: number;
  lambda_mean: number;
  lambda_median: number;
}

export interface Implied {
  ms: number;
  chip: string;
  source: string;
  as_of: string;
  fetched: string;
  index: string;
  ladders: ImpliedLadder[];
  chips: { chip: string; front_label: string; front: number;
    back_label: string; back: number; decline_pa: number }[];
  extras: { slug: string; question: string; outcome: string;
    probability: number; liquidity: number }[];
  summary: {
    front_label: string; front_market: number; front_model: number;
    front_basis: number; sigma_1y_market: number; sigma_1y_model: number;
    sigma_1y_label: string; lambda_1y_median: number; lambda_1y_mean: number;
    decline_market_pa: number; decline_model_pa: number; liquidity: number;
    volume: number; n_ladders: number;
  };
}

/* ------------------------------------------------- the live traded board */

export interface MarketPoint {
  label: string;
  month: string;
  t: number; t1: number; t2: number;
  n_rungs: number; liquidity: number; volume: number;
  /** The market, on its own terms. */
  market: number; market_q25: number; market_q75: number;
  market_bid: number; market_ask: number; market_mean: number;
  market_sigma: number; assumed_share: number;
  /** The raw ladder, and the model put on its strikes. */
  strikes: number[];
  market_surv: Arr; model_surv: Arr; model_surv_pin: Arr;
  /** The same contract in the committed snapshot, and the move since. */
  was: number | null; move: number | null;
  /** The model standing on its own: rent multiple one, no traded input. */
  model: number; model_q25: number; model_q75: number;
  forward: number; model_sigma: number;
  /** The same model with this generation's level pinned to its front month. */
  model_pin: number; model_pin_q25: number; model_pin_q75: number;
  forward_pin: number;
  basis: number; basis_pin: number; lam: number;
  inside: boolean; inside_pin: boolean;
}

export interface MarketChip {
  chip: string; launched: string; capex: number; power: number;
  lcoc: number; cash: number; decay: number;
  anchor: number; anchor_market: number; kappa_implied: number;
  rent_share: number;
  years: number[];
  curve: Arr; forward_curve: Arr; floor_curve: Arr;
  curve_pin: Arr; forward_pin: Arr;
  market_years: number[]; market_curve: Arr;
  points: MarketPoint[];
  /** Weighted log-linear slope over every traded month, %/yr. */
  market_decay: number; model_decay: number;
  /** The two-point version the cross-section tab reports. */
  market_decay_ends: number; model_decay_ends: number;
  basis_front: number; basis_1y: number; basis_1y_label: string;
  basis_back: number;
  rms_basis: number; mean_abs: number;
  liquidity: number; volume: number; n_points: number; n_rungs: number;
  /** The levelised cost that would bring this generation's multiple to one. */
  cost_target: number; implied_capex: number; implied_util: number | null;
}

/** What the traded levels say about the cost stack -- see `cost_side_block`. */
export interface CostSide {
  util: number;
  kappa_spread: number | null;
  rows: {
    chip: string; lcoc: number; target: number; kappa: number;
    capex: number; implied_capex: number; capex_lift: number | null;
    util: number; implied_util: number | null; util_drop: number | null;
    feasible: boolean;
  }[];
}

export interface MarketFit {
  on: boolean;
  prior_weight: number;
  rmse: number; rmse_prior: number;
  rmse_uncalibrated: number; rmse_free: number;
  n_params: number; n_params_free: number;
  chi2: number; chi2_prior: number;
  penalty: number; n_obs: number; evals: number;
  holdout: { contracts: string[]; n: number;
    error: number; error_free: number } | null;
  patch: Record<string, number>;
  params: { key: string; label: string; unit: string; note: string;
    prior: number; value: number; prior_sd: number; post_sd: number;
    pinned: boolean }[];
  /** Generation order, as the fit profiled them. */
  chips: string[];
  level: Record<string, number>;
  obsolescence: Record<string, number>;
  residual: number[];
  /** The whole board again, with every fitted number applied. */
  fitted: {
    summary: Markets["summary"];
    chips: { chip: string; years: number[]; curve_pin: Arr;
      market_years: number[]; market_curve: Arr;
      model_decay: number; market_decay: number;
      rms_basis: number; basis_back: number;
      points: { label: string; t: number; market: number;
        model_pin: number; basis_pin: number; inside_pin: boolean }[] }[];
  };
}

export interface FeedInfo {
  mode: "live" | "snapshot" | "off";
  live: boolean;
  rev: number;
  fetched: string; as_of: string; checked: string;
  age_s: number | null;
  error: string;
  elapsed_ms: number;
  refreshing: boolean;
  enabled: boolean;
  ttl_s: number;
  n_ladders: number;
  source: string; index: string;
  snapshot_as_of: string;
  extras: { slug: string; question: string; outcome: string;
    probability: number; liquidity: number }[];
}

export interface Markets {
  ms: number;
  horizon: number; sharpe: number; obs_depth: number;
  chips: MarketChip[];
  feed: FeedInfo;
  cost_side: CostSide;
  /** Only on `/api/markets/calibrate`. */
  fit?: MarketFit;
  summary: {
    n_points: number; n_rungs: number; n_chips: number;
    liquidity: number; volume: number;
    rms_basis: number; mean_abs: number; rms_level: number;
    hit: number; hit_pin: number;
    worst: { chip: string; label: string; basis_pin: number;
      basis: number } | null;
    lam_1y: number | null;
    move_mean_abs: number | null; move_max: number | null;
    n_moved: number;
    kappa_spread: number | null;
  };
}

export interface MCRow {
  name: string;
  mc: number;
  exact: number;
  se: number;
  /** (mc - exact) / se: the gap in standard errors. */
  z: number;
  fmt: "usd" | "pct";
}

export interface MonteCarlo {
  ms: number;
  t: number[];
  fan: Record<"p05" | "p25" | "p50" | "p75" | "p95", Arr>;
  exact_fan: Record<"p05" | "p25" | "p50" | "p75" | "p95", Arr>;
  mean: Arr;
  exact_mean: Arr;
  exact_median: Arr;
  sample: Arr[];
  rows: MCRow[];
  ito_drag: number;
  terminal_cv: number;
  n_paths: number;
  n_steps: number;
  seed: number;
}

export interface Annex {
  ms: number;
  anchor: { annuity: number; recovery: number; cash: number; full_cost: number; energy: number };
  parity_cap: number;
  spot: number;
  /** Figure 1: projection grid, fan and a few drawn paths. */
  t: number[];
  fan: Record<"p05" | "p25" | "p50" | "p75" | "p95", Arr>;
  sample: Arr[];
  hist_t: number[];
  hist_s: Arr;
  /** Figure 2: the closed-form curve, its posterior, and the indications. */
  tau: number[];
  curve: Arr;
  post: { median: Arr; lo: Arr; hi: Arr };
  prior: { lo: Arr; hi: Arr };
  ess: number;
  n_post: number;
  ind: { tau: number[]; price: Arr; lo: Arr; hi: Arr };
  band_1y: number;
  prior_1y: number;
  /** Equation (10). */
  quote: {
    fair: number; risk_charge: number; model_charge: number; half_spread: number;
    bid: number; offer: number; h_star: number; var_pi: number;
    var_resid: number; hedge_r2: number; spread_pct: number;
  };
  /** Figure 3. */
  cva: { rho: number[]; bp: Arr; now_bp: number; strike: number; lift: number };
}

export interface CrossChip {
  chip: string;
  launched: string;
  capex: number;
  power: number;
  implied_capex: number;
  anchor: number;
  lcoc: number;
  cash: number;
  kappa: number;
  rent_share: number;
  /** This generation's own obsolescence, %/yr. */
  decay: number;
  /** Shape-preserving interpolant through that generation's traded months. */
  market_years: number[];
  market_curve: Arr;
  years: number[];
  /** Median of the simulated paths -- the like-for-like of a traded median. */
  curve: Arr;
  forward_curve: Arr;
  floor_curve: Arr;
  points: { label: string; t: number; market: number; q25: number; q75: number;
    model: number; forward: number }[];
  market_decay: number;
  model_decay: number;
  /** Only computed in the uncalibrated view; the fit answers it directly. */
  implied_depth: number | null;
  depth_at_edge: boolean;
}

export interface FitParam {
  key: string;
  label: string;
  unit: string;
  note: string;
  prior: number;
  value: number;
  prior_sd: number;
  /** Null when the curvature is flat in this direction: not identified. */
  post_sd: number | null;
  pinned: boolean;
}

export interface FitBlock {
  on: boolean;
  prior_weight?: number;
  rmse?: number;
  rmse_prior?: number;
  rmse_uncalibrated?: number;
  rmse_free?: number;
  n_params?: number;
  n_params_free?: number;
  chi2?: number;
  chi2_prior?: number;
  penalty?: number;
  n_obs?: number;
  evals?: number;
  holdout?: { contracts: string[]; n: number; error: number;
    error_free: number } | null;
  /** Every fitted number as a dashboard patch, shared and per chip alike. */
  patch?: Vals;
  params?: FitParam[];
}

export interface Cross {
  ms: number;
  as_of: string;
  obs_depth: number;
  depth_grid: number[];
  decay_grid: Arr;
  chips: CrossChip[];
  fit: FitBlock;
}
