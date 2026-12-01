// Mirrors backend/app/schemas/*.py. Keep in sync with the FastAPI response models.

export type ISODate = string;

export interface Room {
  id: number;
  name: string;
  description?: string | null;
  invite_code: string;
  created_by: number;
  created_at: ISODate;
  member_count: number;
  my_role?: string | null;
  /** Optional member preview; rendered only when the backend includes it. */
  members?: Member[];
}

export interface Member {
  id: number;
  user_id: number;
  name: string;
  email: string;
  role: string;
  joined_at: ISODate;
  /** Presence provided by the backend WebSocket manager. */
  online?: boolean;
}

export type RoomDetail = Room;

export interface Invite {
  room_id: number;
  invite_code: string;
  invite_url: string;
  whatsapp_url: string;
  message: string;
}

export interface ChatMessage {
  id: number;
  room_id: number;
  sender_id: number | null;
  sender_name?: string | null;
  message_text: string;
  message_type: string;
  provider_message_id?: string | null;
  created_at: ISODate;
}

export interface MessageWithBot {
  message: ChatMessage;
  bot_reply?: Record<string, unknown> | null;
}

export type WatchType = "flight" | "stock" | "job_notification" | "topic";
export type WatchStatus = "active" | "paused" | "completed" | "deleted" | "failed";

export interface FlightRule {
  watch_type: "flight";
  origin: string;
  destination: string;
  travel_date: string;
  return_date?: string | null;
  condition: "below" | "above";
  target_price: number;
  currency: string;
  travel_class?: string | null;
  passengers: number;
}

export interface StockRule {
  watch_type: "stock";
  symbol: string;
  exchange?: "NSE" | "BSE" | null;
  condition: "absolute_change_greater_than" | "price_below" | "price_above";
  threshold_percent?: number | null;
  target_price?: number | null;
  direction: "up" | "down" | "either";
}

export interface JobRule {
  watch_type: "job_notification";
  keywords: string[];
  organization?: string | null;
  domains: string[];
}

/** Anything else: a product price (Google Shopping) or new results for a search. */
export interface TopicRule {
  watch_type: "topic";
  query: string;
  source: "web" | "news" | "shopping" | "jobs";
  mode: "new_results" | "price_below" | "price_above";
  target_price?: number | null;
  currency: string;
}

export type WatchRule = FlightRule | StockRule | JobRule | TopicRule;

export interface Observation {
  id?: number;
  observed_value: number | null;
  observed_data?: Record<string, unknown>;
  checked_at: ISODate;
}

export interface Watch {
  id: number;
  room_id: number;
  created_by: number;
  watch_type: WatchType;
  rule_json: WatchRule;
  status: WatchStatus;
  check_interval: number;
  last_checked_at?: ISODate | null;
  next_check_at?: ISODate | null;
  last_triggered_at?: ISODate | null;
  last_alert_at?: ISODate | null;
  booked_by_id?: number | null;
  completed_at?: ISODate | null;
  created_at: ISODate;
  /** Optional extras; rendered only when the backend returns them. */
  latest_value?: number | string | null;
  history?: Observation[];
}

export interface ParseResult {
  understood: boolean;
  watch_type?: WatchType | null;
  rule?: WatchRule | null;
  missing_fields: string[];
  follow_up_question?: string | null;
  parser: string;
}

export type VoteChoice = "yes" | "no" | "wait";

export interface VoteSummary {
  alert_id: number;
  yes: number;
  no: number;
  wait: number;
  total_votes: number;
  total_members: number;
  my_vote?: VoteChoice | null;
  user_votes?: Record<string, string>;
}

export interface AlertSource {
  title?: string;
  url?: string;
  domain?: string;
  [key: string]: unknown;
}

export type VerificationStatus =
  | "verified"
  | "no_change"
  | "needs_review"
  | "flagged"
  | "unverified"
  | "not_applicable"
  | string;

export interface VerificationTraceStep {
  agent: string;
  handle?: string | null;
  action: string;
  status: string;
  summary: string;
  source_urls: string[];
  timestamp: ISODate;
  decision: string;
  confidence?: number | null;
  latency_ms?: number | null;
  band_message_id?: string | null;
  band_room_url?: string | null;
}

export interface Alert {
  id: number;
  room_id: number;
  watch_id: number;
  title: string;
  observed_value?: string | null;
  explanation?: string | null;
  sources: AlertSource[];
  verification_status: VerificationStatus;
  verification_trace?: VerificationTraceStep[];
  event_key: string;
  created_at: ISODate;
  payload?: Record<string, unknown> | null;
  votes?: VoteSummary | null;
}

export interface CompleteResponse {
  alert_id: number;
  watch_id: number;
  watch_status: string;
  booked_by: string;
  message: string;
}

export type TravelMode = "flight" | "train" | "bus" | "cab" | "mixed";
export type LegMode = "flight" | "train" | "bus" | "cab";
export type TravelPreference = "best_fit" | "cheapest" | "fastest" | "comfort" | "fewer_transfers";

export interface TravelSearchRequest {
  origin: string;
  destination: string;
  departure_date: string;
  return_date?: string | null;
  travelers?: number;
  budget?: number | null;
  currency?: string;
  modes?: TravelMode[];
  preference?: TravelPreference;
  travel_class?: "economy" | "premium_economy" | "business" | "first" | null;
  room_id?: number | null;
  verify_with_lyzr?: boolean;
  share_to_band?: boolean;
}

export interface TravelLeg {
  mode: LegMode;
  provider: string;
  operator?: string | null;
  route: string;
  departure_time?: string | null;
  arrival_time?: string | null;
  duration_minutes?: number | null;
  duration_text?: string | null;
  stops?: number | null;
  fare?: number | null;
  currency?: string | null;
  booking_url?: string | null;
  retrieved_at: ISODate;
  notes?: string | null;
}

export interface TravelOption {
  id: string;
  mode: TravelMode;
  provider: string;
  is_mixed: boolean;
  route: string;
  departure_time?: string | null;
  arrival_time?: string | null;
  duration_minutes?: number | null;
  duration_text?: string | null;
  stops_or_transfers?: number | null;
  fare?: number | null;
  cab_fare?: number | null;
  fare_complete: boolean;
  currency: string;
  booking_url?: string | null;
  retrieved_at: ISODate;
  legs: TravelLeg[];
  badges: string[];
  tradeoff_summary: string;
  within_budget?: boolean | null;
  score: number;
  data_source_type: "live";
  watch_rule?: FlightRule | null;
}

export interface ProviderStatus {
  provider: string;
  mode: string;
  status: "available" | "missing_credentials" | "no_results" | "error";
  detail: string;
  required_env_vars: string[];
}

export interface TravelRecommendations {
  cheapest_id?: string | null;
  fastest_id?: string | null;
  best_fit_id?: string | null;
  cheapest_summary?: string | null;
  fastest_summary?: string | null;
  best_fit_summary?: string | null;
}

export interface TravelSearchResponse {
  query: Record<string, unknown>;
  options: TravelOption[];
  recommendations: TravelRecommendations;
  tradeoff_explanation: string;
  provider_statuses: ProviderStatus[];
  lyzr_analysis?: {
    best_fit_option_id?: string | null;
    fit_verified?: boolean;
    explanation?: string;
    warnings?: string[];
    latency_ms?: number | null;
    error?: string;
  } | null;
  band_shared: boolean;
  retrieved_at: ISODate;
}

export interface TravelShareRequest {
  room_id: number;
  option: TravelOption;
  note?: string | null;
  share_to_band?: boolean;
}
