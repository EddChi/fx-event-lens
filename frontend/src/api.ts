// Types and fetch helpers for the API (spec section 6.3). It only reads, except for
// paper trading rules (spec section 23), price alerts (section 38) and imported Coinbase
// trades (section 40).

export interface UpcomingEvent {
  release_at_utc: string;
  currency: string;
  title: string;
  impact: string;
  forecast: string | null;
  previous: string | null;
  event_code: string | null;
  occurrence_id: number | null;
  source: string;
}

export interface NewsItem {
  id: string;
  published_at_utc: string;
  headline: string;
  summary: string | null;
  source: string;
  url: string | null;
  category: string | null;
  region: string | null; // US, UK, "US and UK", or null
  sentiment: "positive" | "negative" | "neutral" | null; // FinBERT label, null if not scored
  sentiment_score: number | null;
}

export interface Candle {
  ts_utc: string; // candle start time
  o: number;
  h: number;
  l: number;
  c: number;
  bid_c: number | null;
  ask_c: number | null;
  volume: number;
  complete: boolean;
}

export interface Window {
  occurrence_id: number;
  event_code: string;
  release_at_utc: string;
  instrument: string;
  granularity: string;
  candles: Candle[];
}

export interface Metrics {
  instrument: string;
  pips_t1: number | null;
  pips_t5: number | null;
  pips_t15: number | null;
  pips_t60: number | null;
  max_up_60: number | null;
  max_down_60: number | null;
  range_60: number | null;
  null_reason: string | null;
  computed_at: string;
}

export interface PastRelease {
  occurrence_id: number;
  release_at_utc: string;
  actual: number | null;
  /** The actual rounded as the agency publishes it (CPI 0.27 from FRED is 0.3). */
  actual_published: number | null;
  /** From the weekly calendar, and for older US releases from Finance Calendar. */
  forecast: number | null;
  /** actual_published minus forecast. */
  surprise: number | null;
  previous: number | null;
  unit: string | null;
  metrics: Metrics | null;
  shared_with: string[]; // other tracked events out in the same minute
}

export interface EventHistory {
  code: string;
  name: string;
  currency: string;
  impact: string;
  release_time_local: string;
  release_tz: string;
  time_verified: boolean;
  total: number; // past releases stored, more than `releases` may hold
  oldest_at_utc: string | null; // the first of them
  releases: PastRelease[];
}

export interface SurpriseGroup {
  name: string;
  releases: number;
  right_t1: number; // the pair went the way the surprise pointed
  moved_t1: number; // out of the moves that were not zero
  right_t60: number;
  moved_t60: number;
  trades: { exit: number; mean_net: number | null; t_score: number | null }[];
}

/** What followed when the figure was above or below its forecast (spec section 32). */
export interface SurpriseStudy {
  code: string;
  pair: string;
  releases: number;
  no_surprise: number;
  groups: SurpriseGroup[]; // empty for an event that is not part of the study
}

export type Verdict = "holds" | "luck" | "few";

/** How often something happened, and whether that holds up (spec section 35). */
export interface Tally {
  hits: number;
  of: number;
  verdict: Verdict;
}

export interface ExpectSize {
  releases: number;
  typical: number; // half of the moves after 60 minutes were smaller
  most: number; // 8 in 10 were no larger
}

/** What past releases say to expect. Directions are the event's own currency. */
export interface EventExpect {
  code: string;
  pair: string;
  name: string;
  currency: string;
  releases: number;
  since: string | null;
  recent: ExpectSize | null; // since 2025
  all_years: ExpectSize | null;
  shared: number; // releases out in the same minute as another tracked event
  stands_out: Tally; // the half hour after moved more than the half hour before
  up_t60: Tally;
  surprises: {
    beats: number;
    beats_up: number;
    misses: number;
    misses_down: number;
    right_t1: Tally;
    right_t60: Tally;
    bigger: {
      larger_from: number;
      after_smaller: number | null;
      after_larger: number | null;
      verdict: Verdict;
    } | null;
  } | null; // null for an event without past forecasts
}

export interface Run {
  command: string;
  finished_at: string;
  summary: string | null;
}

export interface Health {
  database: string;
  last_runs: Run[];
}

export class ApiError extends Error {}

// Online, an expired Cloudflare sign-in also ends up here: the redirect to the sign-in page
// is one a fetch may not follow.
const UNREACHABLE = import.meta.env.DEV
  ? "Could not reach the API. Is `fxlens serve` running?"
  : "Could not reach the API. Reload the page to sign in again.";

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, { signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(UNREACHABLE);
  }
  if (!resp.ok) {
    throw new ApiError(`The API answered ${resp.status} for ${path}`);
  }
  return (await resp.json()) as T;
}

/** Send a request that changes something. The API answers 4xx with a `detail` message. */
async function send(method: "POST" | "DELETE", path: string, body?: unknown): Promise<Response> {
  let resp: Response;
  try {
    resp = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(UNREACHABLE);
  }
  if (!resp.ok) {
    let detail = "";
    try {
      const data = (await resp.json()) as { detail?: unknown };
      if (typeof data.detail === "string") detail = `: ${data.detail}`;
    } catch {
      // no JSON body
    }
    throw new ApiError(`The API answered ${resp.status}${detail}`);
  }
  return resp;
}

/** POST a JSON body (or none) and read the JSON answer. */
export async function postJson<T>(path: string, body?: unknown): Promise<T> {
  return (await (await send("POST", path, body)).json()) as T;
}

/** DELETE, expecting an empty answer. */
export async function deletePath(path: string): Promise<void> {
  await send("DELETE", path);
}

export interface EventChoice {
  code: string;
  name: string;
  currency: string;
}

export interface BacktestTrade {
  event_code: string;
  release_at_utc: string;
  side: "long" | "short" | null; // null when no trade was taken
  signal: number | null; // mid move at entry, pips
  entry_price: number | null;
  exit_price: number | null;
  gross: number | null; // pips before costs
  net: number | null; // pips after the spread
  skipped: string | null;
}

export interface BacktestSummary {
  releases: number;
  trades: number;
  wins: number;
  total_net: number | null;
  mean_net: number | null;
  median_net: number | null;
  mean_gross: number | null;
  mean_cost: number | null;
  best: number | null;
  worst: number | null;
  t_score: number | null; // under about 2 in size: could well be luck
}

export interface Backtest {
  pair: string;
  event: string | null;
  events: EventChoice[];
  rule: {
    entry: number; // minutes from the release; negative (before it) for buy_usd and sell_usd
    exit: number;
    mode: "follow" | "fade" | "buy_usd" | "sell_usd";
    min_move: number; // 0 for buy_usd and sell_usd, which do not use it
  };
  trades: BacktestTrade[]; // newest first
  summary: BacktestSummary;
  no_candles: number;
}

/** One rule with several entry and exit times (spec section 26). */
export interface BacktestGrid {
  pair: string;
  event: string | null;
  mode: string;
  min_move: number;
  entries: number[]; // rows, earliest first
  exits: number[]; // columns, earliest first
  cells: { entry: number; exit: number; summary: BacktestSummary | null }[]; // row by row
}

export interface EventSummary {
  code: string;
  name: string;
  currency: string;
  impact: string;
  releases: number; // past releases stored
  last_release_at_utc: string | null;
  reactions: number; // releases with a 60 minute move for the pair
  median_size_t60: number | null; // pips, ignoring direction
  median_range_60: number | null;
}

export interface SpreadMinute {
  minute: number;
  median: number | null;
  widest: number | null;
  releases: number;
}

export interface SpreadRelease {
  occurrence_id: number;
  release_at_utc: string;
  normal: number | null;
  at_release: number | null;
  at_1: number | null;
  at_5: number | null;
  at_15: number | null;
  peak: number | null;
  peak_minute: number | null;
  back_to_normal: number | null;
}

/** GET /api/events/{code}/spread: the bid/ask spread around past releases. */
export interface EventSpread {
  code: string;
  pair: string;
  releases: number;
  normal: number | null;
  peak: number | null;
  back_to_normal: number | null;
  not_back: number;
  minutes: SpreadMinute[];
  by_release: SpreadRelease[];
}

/** GET /api/events/{code}/paths: the move minute by minute around past releases. */
export interface EventPaths {
  code: string;
  pair: string;
  first_minute: number; // minutes from the release of the first value in `moves`
  releases: {
    occurrence_id: number;
    release_at_utc: string;
    moves: (number | null)[]; // pips from the price before the release, one per minute
  }[]; // newest first
}

export interface PaperTrade {
  release_at_utc: string;
  side: "long" | "short" | null; // null when no trade was taken
  signal: number | null;
  entry_price: number | null;
  exit_price: number | null;
  gross: number | null;
  net: number | null;
  skipped: string | null;
  message_sent_at: string | null; // null: recorded too late to announce
}

/** One saved rule from GET /api/paper (spec section 23). */
export interface PaperRule {
  id: number;
  event_code: string;
  event_name: string;
  pair: string;
  rule: Backtest["rule"];
  description: string;
  created_at: string;
  stopped_at: string | null;
  summary: BacktestSummary;
  trades: PaperTrade[]; // newest first
}

/** GET /api/paper/spikes: pretend trades on Coinbase's price spikes (spec section 39) */
export interface Spikes {
  since: string;
  stake: number; // pounds in each trade
  checked_to: string | null; // null: no check has run yet
  order: { set_at: string; normal: number; price: number } | null; // null while a trade is open
  trades: SpikeTrade[]; // newest first
}

export interface SpikeTrade {
  bought_at: string;
  buy_price: number;
  target: number; // the normal price it waits to sell at
  sold_at: string | null; // null: still open
  sell_price: number | null;
  reached: boolean | null; // false: sold after 24 hours, not back at normal
  profit: number | null; // pounds on the stake, after fees
}

export interface PaperSaved {
  created: boolean; // false: the same rule was already being watched
  rule: PaperRule;
}

export interface OutlookSide {
  month: string; // its first day, "2026-10-01"
  inflation: number;
  jobless: number;
  pull: number;
}

export interface OutlookCheck {
  weeks: number;
  due: string;
  dollar: number | null; // the dollar's gain against the pound by then, 0.01 is 1%
  right: boolean | null; // null: not known yet
}

export type Lean = "dollars" | "pounds" | "neither";

/** GET /api/outlook (spec section 37) */
export interface Outlook {
  since: string | null; // when the newest call's view began
  calls: {
    week: string;
    decided_at: string;
    view: Lean;
    us: OutlookSide;
    uk: OutlookSide;
    checks: OutlookCheck[];
  }[]; // newest first
  hit_rates: {
    weeks: number;
    right: number;
    usual: number;
    chance: number;
    live_right: number;
    live_of: number;
  }[];
  history: { start: string; view: Lean; dollar: number | null }[]; // newest first
}

/** One alert from GET /api/price-alerts (spec section 38). */
export interface PriceAlert {
  id: number;
  market: string;
  direction: "up" | "down" | "either";
  price: number | null; // set for a level
  percent: number | null; // set, with minutes, for a fast move
  minutes: number | null;
  created_at: string;
  done: boolean; // a level that has gone off; a move alert stays on
  last_hit_at: string | null; // the minute the price was there
  last_price: number | null;
  last_sent_at: string | null;
}

/** One sale of USDC for pounds, with the purchases it used up (spec section 40). */
export interface TradeTrip {
  opened: string; // the first of those purchases
  closed: string;
  held_hours: number; // average, weighted by amount
  usdc: number;
  paid: number; // pounds
  received: number;
  fees: number;
  profit: number;
  percent: number;
  from_pound: number | null; // the part GBP/USD explains; null without a market rate
  from_coinbase: number | null; // the rest of the profit
  bought_near: string[]; // events released within an hour of the purchase
  sold_near: string[];
}

export interface TradeGroup {
  heading: string;
  name: string;
  trips: number;
  won: number;
  profit: number;
  percent: number; // the middle trip
  held_hours: number; // the middle trip
}

/** GET /api/trades: the user's own Coinbase record. */
export interface Trades {
  first: string | null;
  last: string | null;
  imported_at: string | null;
  total: TradeGroup | null;
  fees: number;
  holding: { usdc: number; paid: number; worth: number | null; priced_at: string | null } | null;
  unmatched_usdc: number;
  moved_out_usdc: number;
  waiting: number;
  groups: TradeGroup[];
  trips: TradeTrip[]; // newest first
}

export interface TradesImported {
  added: number;
  known: number;
  unread: Record<string, number>; // USDC rows not understood, by transaction type
}
