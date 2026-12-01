"use client";

import {
  AlertTriangle,
  ArrowRight,
  ArrowUpRight,
  Bus,
  Car,
  CheckCircle2,
  Clock,
  Compass,
  Eye,
  GitMerge,
  Plane,
  Share2,
  ShieldCheck,
  TrainFront,
} from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { PageContainer } from "@/components/app-shell";
import { ErrorState, PageHeader } from "@/components/common";
import { useRooms } from "@/components/rooms/rooms-context";
import { Button } from "@/components/ui/button";
import { Badge, Card } from "@/components/ui/card";
import { Field, Input, NativeSelect } from "@/components/ui/field";
import { api } from "@/lib/api";
import { dateTime, money, relativeTime } from "@/lib/format";
import type {
  LegMode,
  ProviderStatus,
  TravelMode,
  TravelOption,
  TravelPreference,
  TravelSearchResponse,
} from "@/lib/types";
import { cn } from "@/lib/utils";

const ALL_MODES: { value: TravelMode; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { value: "flight", label: "Flight", icon: Plane },
  { value: "train", label: "Train", icon: TrainFront },
  { value: "bus", label: "Bus", icon: Bus },
  { value: "cab", label: "Cab", icon: Car },
  { value: "mixed", label: "Mixed (Train/Flight + Cab)", icon: GitMerge },
];

const PREFERENCES: { value: TravelPreference; label: string }[] = [
  { value: "best_fit", label: "Best fit (balanced)" },
  { value: "cheapest", label: "Cheapest first" },
  { value: "fastest", label: "Fastest first" },
  { value: "fewer_transfers", label: "Fewer transfers" },
  { value: "comfort", label: "Most comfortable" },
];

function ModeIcon({ mode, className }: { mode: TravelMode | LegMode; className?: string }) {
  const Icon =
    mode === "flight"
      ? Plane
      : mode === "train"
        ? TrainFront
        : mode === "bus"
          ? Bus
          : mode === "cab"
            ? Car
            : GitMerge;
  return <Icon className={cn("size-4", className)} />;
}

function defaultDateOffset(days: number): string {
  const d = new Date(Date.now() + days * 86_400_000);
  return d.toISOString().slice(0, 10);
}

export default function TravelPlannerPage() {
  const { rooms } = useRooms();

  const [origin, setOrigin] = useState("Bengaluru");
  const [destination, setDestination] = useState("Patna");
  const [departureDate, setDepartureDate] = useState(() => defaultDateOffset(14));
  const [returnDate, setReturnDate] = useState("");
  const [travelers, setTravelers] = useState(1);
  const [budget, setBudget] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [preference, setPreference] = useState<TravelPreference>("best_fit");
  const [modes, setModes] = useState<TravelMode[]>(["flight", "train", "bus", "cab", "mixed"]);
  const [roomId, setRoomId] = useState<number | "">(rooms[0]?.id ?? "");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TravelSearchResponse | null>(null);
  const [modeFilter, setModeFilter] = useState<"all" | TravelMode>("all");
  const [sortBy, setSortBy] = useState<"best_fit" | "cheapest" | "fastest">("best_fit");
  const [busyActionId, setBusyActionId] = useState<string | null>(null);

  const selectedRoomId = roomId === "" ? rooms[0]?.id : Number(roomId);

  function toggleMode(m: TravelMode) {
    setModes((prev) => {
      if (prev.includes(m)) {
        return prev.length > 1 ? prev.filter((x) => x !== m) : prev;
      }
      return [...prev, m];
    });
  }

  async function searchTrips(e: React.FormEvent) {
    e.preventDefault();
    if (origin.trim().length < 2 || destination.trim().length < 2) {
      return setError("Enter both an origin and a destination.");
    }
    if (!departureDate) {
      return setError("Select a departure date.");
    }
    setBusy(true);
    setError(null);
    try {
      const parsedBudget = budget.trim() ? Number(budget) : null;
      const res = await api.travel.search({
        origin: origin.trim(),
        destination: destination.trim(),
        departure_date: departureDate,
        return_date: returnDate || null,
        travelers,
        budget: parsedBudget && parsedBudget > 0 ? parsedBudget : null,
        currency,
        modes,
        preference,
        room_id: selectedRoomId || null,
        verify_with_lyzr: true,
        share_to_band: false,
      });
      setResult(res);
      setSortBy(preference === "cheapest" || preference === "fastest" ? preference : "best_fit");
      setModeFilter("all");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not search travel options");
    } finally {
      setBusy(false);
    }
  }

  const displayedOptions = useMemo(() => {
    if (!result) return [];
    const filtered =
      modeFilter === "all" ? result.options : result.options.filter((o) => o.mode === modeFilter);
    const copy = [...filtered];
    if (sortBy === "cheapest") {
      copy.sort(
        (a, b) =>
          Number(a.fare == null) - Number(b.fare == null) ||
          Number(!a.fare_complete) - Number(!b.fare_complete) ||
          (a.fare ?? Number.MAX_SAFE_INTEGER) - (b.fare ?? Number.MAX_SAFE_INTEGER),
      );
    } else if (sortBy === "fastest") {
      copy.sort(
        (a, b) =>
          Number(a.duration_minutes == null) - Number(b.duration_minutes == null) ||
          (a.duration_minutes ?? Number.MAX_SAFE_INTEGER) - (b.duration_minutes ?? Number.MAX_SAFE_INTEGER),
      );
    } else {
      copy.sort((a, b) => a.score - b.score);
    }
    return copy;
  }, [result, modeFilter, sortBy]);

  async function watchFlight(opt: TravelOption) {
    if (!opt.watch_rule) return;
    if (!selectedRoomId) {
      toast.error("Create or select a room first to save a watch.");
      return;
    }
    setBusyActionId(`watch:${opt.id}`);
    try {
      const created = await api.watches.create({
        room_id: selectedRoomId,
        watch_type: "flight",
        rule: opt.watch_rule,
        check_interval: 30,
      });
      toast.success(`Watch #${created.id} saved. Alerts will post to your room.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save flight watch");
    } finally {
      setBusyActionId(null);
    }
  }

  async function shareToRoom(opt: TravelOption) {
    if (!selectedRoomId) {
      toast.error("Create or select a room first to share.");
      return;
    }
    setBusyActionId(`share:${opt.id}`);
    try {
      await api.travel.share({
        room_id: selectedRoomId,
        option: opt,
        share_to_band: true,
      });
      toast.success("Shared itinerary option with the room.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not share option");
    } finally {
      setBusyActionId(null);
    }
  }

  return (
    <PageContainer className="max-w-6xl space-y-6 pb-16">
      <PageHeader
        title="Multi-mode travel planner"
        description="Compare live flights, trains, buses, cabs, and mixed door-to-door itineraries with transparent provider fares."
      />

      {/* Search Form */}
      <Card className="rounded-[22px] border border-black/[0.06] bg-white p-5 shadow-[0_2px_12px_rgb(0_0_0/0.02)] sm:p-6">
        <form onSubmit={searchTrips} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Origin" htmlFor="travel-origin">
              <Input
                id="travel-origin"
                value={origin}
                onChange={(e) => setOrigin(e.target.value)}
                placeholder="Bengaluru or BLR"
              />
            </Field>
            <Field label="Destination" htmlFor="travel-dest">
              <Input
                id="travel-dest"
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
                placeholder="Patna or Kankarbagh, Patna"
              />
            </Field>
            <Field label="Departure date" htmlFor="travel-dep">
              <Input
                id="travel-dep"
                type="date"
                value={departureDate}
                onChange={(e) => setDepartureDate(e.target.value)}
              />
            </Field>
            <Field label="Return date (optional)" htmlFor="travel-ret">
              <Input
                id="travel-ret"
                type="date"
                value={returnDate}
                onChange={(e) => setReturnDate(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Field label="Travelers" htmlFor="travel-pax">
              <NativeSelect
                id="travel-pax"
                value={travelers}
                onChange={(e) => setTravelers(Number(e.target.value))}
              >
                {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => (
                  <option key={n} value={n}>
                    {n} {n === 1 ? "traveler" : "travelers"}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label="Budget (optional)" htmlFor="travel-budget">
              <Input
                id="travel-budget"
                type="number"
                min={1}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                placeholder="e.g. 6500"
              />
            </Field>
            <Field label="Currency" htmlFor="travel-currency">
              <NativeSelect
                id="travel-currency"
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              >
                {["INR", "USD", "EUR", "GBP"].map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label="Optimize for" htmlFor="travel-pref">
              <NativeSelect
                id="travel-pref"
                value={preference}
                onChange={(e) => setPreference(e.target.value as TravelPreference)}
              >
                {PREFERENCES.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label="Share / Watch Room" htmlFor="travel-room">
              <NativeSelect
                id="travel-room"
                value={selectedRoomId ?? ""}
                onChange={(e) => setRoomId(e.target.value ? Number(e.target.value) : "")}
                disabled={!rooms.length}
              >
                {!rooms.length && <option value="">No rooms yet</option>}
                {rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] font-medium text-muted-foreground">Modes:</span>
              {ALL_MODES.map(({ value, label, icon: Icon }) => {
                const active = modes.includes(value);
                return (
                  <button
                    key={value}
                    type="button"
                    onClick={() => toggleMode(value)}
                    aria-pressed={active}
                    className={cn(
                      "inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12.5px] font-medium transition",
                      active
                        ? "border-[#191919] bg-[#191919] text-white"
                        : "border-black/[0.08] bg-muted/40 text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <Icon className="size-3.5" />
                    {label}
                  </button>
                );
              })}
            </div>
            <Button type="submit" loading={busy} className="rounded-full bg-[#191919] px-6 text-white hover:bg-black">
              <Compass className="size-4" /> Compare options
            </Button>
          </div>
        </form>
      </Card>

      {error && <ErrorState message={error} />}

      {result && (
        <div className="space-y-6">
          {/* Recommendations + Plain-Language Tradeoffs */}
          <Card className="rounded-[22px] border border-black/[0.06] bg-white p-5 shadow-[0_2px_12px_rgb(0_0_0/0.02)] sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[12px] font-medium uppercase tracking-wider text-muted-foreground">
                  Tradeoff summary
                </p>
                <p className="mt-1.5 max-w-4xl text-[14.5px] leading-relaxed text-foreground">
                  {result.tradeoff_explanation}
                </p>
              </div>
              <span className="text-[12px] text-muted-foreground" title={dateTime(result.retrieved_at)}>
                Retrieved {relativeTime(result.retrieved_at)}
              </span>
            </div>

            {result.lyzr_analysis && (
              <div
                className={cn(
                  "mt-4 flex items-start gap-2.5 rounded-2xl border p-3.5 text-[13px]",
                  result.lyzr_analysis.error
                    ? "border-amber-200/80 bg-amber-50/60 text-amber-950"
                    : "border-emerald-200/80 bg-emerald-50/50 text-emerald-950",
                )}
              >
                <ShieldCheck className={cn("mt-0.5 size-4 shrink-0", result.lyzr_analysis.error ? "text-amber-700" : "text-emerald-700")} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-medium">
                      Lyzr Itinerary Fit Verification
                      {result.lyzr_analysis.best_fit_option_id ? ` · Recommended: ${result.lyzr_analysis.best_fit_option_id}` : ""}
                    </p>
                    {typeof result.lyzr_analysis.latency_ms === "number" && (
                      <span className="rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-medium text-emerald-900">
                        {result.lyzr_analysis.latency_ms} ms
                      </span>
                    )}
                  </div>
                  {result.lyzr_analysis.explanation ? (
                    <p className="mt-0.5 text-emerald-900/90">{result.lyzr_analysis.explanation}</p>
                  ) : result.lyzr_analysis.error ? (
                    <p className="mt-0.5 text-amber-900/90">
                      Lyzr verification was unavailable for this search ({result.lyzr_analysis.error}). Provider fares and links remain verified directly from source APIs.
                    </p>
                  ) : null}
                  {result.lyzr_analysis.warnings && result.lyzr_analysis.warnings.length > 0 && (
                    <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[12px] text-emerald-900/85">
                      {result.lyzr_analysis.warnings.map((w, idx) => (
                        <li key={idx}>{w}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}

            <div className="mt-5 grid gap-3 sm:grid-cols-3">
              {[
                { label: "Cheapest", value: result.recommendations.cheapest_summary, sort: "cheapest" as const },
                { label: "Fastest", value: result.recommendations.fastest_summary, sort: "fastest" as const },
                { label: "Best fit", value: result.recommendations.best_fit_summary, sort: "best_fit" as const },
              ].map((rec) => (
                <button
                  key={rec.label}
                  type="button"
                  onClick={() => setSortBy(rec.sort)}
                  className={cn(
                    "cursor-pointer rounded-2xl border p-4 text-left transition",
                    sortBy === rec.sort
                      ? "border-[#191919] bg-[#fafaf8]"
                      : "border-black/[0.06] bg-white hover:bg-muted/30",
                  )}
                >
                  <p className="text-[11.5px] font-medium uppercase tracking-wider text-muted-foreground">
                    {rec.label}
                  </p>
                  <p className="mt-1 text-[14px] font-semibold text-foreground">
                    {rec.value ?? "No priced/timed option returned"}
                  </p>
                </button>
              ))}
            </div>
          </Card>

          {/* Filter & Sort Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5">
              {(["all", "flight", "train", "bus", "cab", "mixed"] as const).map((m) => {
                const count =
                  m === "all" ? result.options.length : result.options.filter((o) => o.mode === m).length;
                if (m !== "all" && count === 0) return null;
                return (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setModeFilter(m)}
                    className={cn(
                      "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full border px-3.5 text-[12.5px] font-medium transition",
                      modeFilter === m
                        ? "border-[#191919] bg-[#191919] text-white"
                        : "border-black/[0.08] bg-white text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {m === "all" ? "All modes" : m === "mixed" ? "Mixed" : m[0].toUpperCase() + m.slice(1)}
                    <span className="opacity-70 tabular-nums">{count}</span>
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2 text-[12.5px]">
              <span className="text-muted-foreground">Sort:</span>
              {(["best_fit", "cheapest", "fastest"] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setSortBy(s)}
                  className={cn(
                    "cursor-pointer rounded-full px-3 py-1 font-medium transition",
                    sortBy === s ? "bg-black/[0.08] text-foreground" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {s === "best_fit" ? "Best fit" : s[0].toUpperCase() + s.slice(1)}
                </button>
              ))}
            </div>
          </div>

          {/* Comparable Options */}
          {displayedOptions.length === 0 ? (
            <Card className="rounded-[20px] border-dashed p-10 text-center">
              <p className="font-medium">No live options matched this filter</p>
              <p className="mt-1 text-sm text-muted-foreground">
                Check the provider availability section below to see which credentials or routes returned data.
              </p>
            </Card>
          ) : (
            <div className="space-y-4">
              {displayedOptions.map((opt) => (
                <TravelOptionCard
                  key={opt.id}
                  opt={opt}
                  busyActionId={busyActionId}
                  hasRoom={Boolean(selectedRoomId)}
                  onWatch={() => watchFlight(opt)}
                  onShare={() => shareToRoom(opt)}
                />
              ))}
            </div>
          )}

          {/* Provider Statuses (Transparent Creds / Data Availability) */}
          <Card className="rounded-[22px] border border-black/[0.06] bg-white p-5 sm:p-6">
            <h2 className="text-[14px] font-semibold text-foreground">Provider status & required credentials</h2>
            <p className="mt-1 text-[12.5px] text-muted-foreground">
              Only real live provider data is shown. Unavailable or unconfigured providers are never replaced with mock fares.
            </p>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {result.provider_statuses.map((ps, i) => (
                <ProviderStatusItem key={`${ps.provider}-${ps.mode}-${i}`} ps={ps} />
              ))}
            </div>
          </Card>
        </div>
      )}
    </PageContainer>
  );
}

function TravelOptionCard({
  opt,
  busyActionId,
  hasRoom,
  onWatch,
  onShare,
}: {
  opt: TravelOption;
  busyActionId: string | null;
  hasRoom: boolean;
  onWatch: () => void;
  onShare: () => void;
}) {
  return (
    <Card className="overflow-hidden rounded-[22px] border border-black/[0.06] bg-white p-5 shadow-[0_2px_12px_rgb(0_0_0/0.02)] transition-shadow hover:shadow-[0_6px_24px_rgb(0_0_0/0.04)] sm:p-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0 flex-1 space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-black/[0.05] px-2.5 py-1 text-[12px] font-semibold capitalize text-foreground">
              <ModeIcon mode={opt.mode} className="size-3.5" />
              {opt.mode}
            </span>
            <span className="text-[13px] font-medium text-muted-foreground">{opt.provider}</span>
            {opt.badges.map((b) => (
              <Badge
                key={b}
                tone={
                  b === "Best fit" || b === "Within budget"
                    ? "primary"
                    : b === "Over budget"
                      ? "danger"
                      : b === "Cheapest" || b === "Fastest"
                        ? "warning"
                        : "neutral"
                }
              >
                {b}
              </Badge>
            ))}
          </div>

          <h3 className="flex flex-wrap items-center gap-2 text-[17px] font-semibold text-foreground">
            <span>{opt.route}</span>
            {opt.duration_text && (
              <span className="inline-flex items-center gap-1 text-[13px] font-normal text-muted-foreground">
                <Clock className="size-3.5" /> {opt.duration_text}
              </span>
            )}
          </h3>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted-foreground">
            {(opt.departure_time || opt.arrival_time) && (
              <span>
                {opt.departure_time ?? "—"} <ArrowRight className="inline size-3" /> {opt.arrival_time ?? "—"}
              </span>
            )}
            {opt.stops_or_transfers !== null && opt.stops_or_transfers !== undefined && (
              <span>
                {opt.stops_or_transfers === 0
                  ? "Direct / Nonstop"
                  : `${opt.stops_or_transfers} ${opt.is_mixed ? "transfer" : "stop"}${opt.stops_or_transfers === 1 ? "" : "s"}`}
              </span>
            )}
            <span title={dateTime(opt.retrieved_at)}>Retrieved {relativeTime(opt.retrieved_at)}</span>
          </div>

          <p className="text-[13.5px] leading-relaxed text-foreground/85">{opt.tradeoff_summary}</p>
        </div>

        {/* Fare column */}
        <div className="shrink-0 md:text-right">
          {opt.fare !== null && opt.fare !== undefined ? (
            <>
              <p className="font-serif text-[32px] font-normal leading-none tracking-[-0.02em] text-[#191919] tabular-nums">
                {money(opt.fare, opt.currency)}
              </p>
              <p className="mt-1 text-[11.5px] text-muted-foreground">
                {opt.cab_fare !== null && opt.cab_fare !== undefined && opt.is_mixed
                  ? `Includes ${money(opt.cab_fare, opt.currency)} cab`
                  : opt.fare_complete
                    ? "Live provider fare"
                    : "Partial fare"}
              </p>
            </>
          ) : (
            <>
              <p className="text-[14px] font-semibold text-muted-foreground">Fare unavailable</p>
              {opt.cab_fare !== null && opt.cab_fare !== undefined && (
                <p className="mt-1 text-[12px] text-emerald-700">
                  Cab transfer: {money(opt.cab_fare, opt.currency)}
                </p>
              )}
            </>
          )}
        </div>
      </div>

      {/* Multi-leg breakdown */}
      {opt.legs.length > 0 && (
        <div className="mt-4 space-y-2 border-t border-black/[0.05] pt-3.5">
          {opt.legs.map((leg, idx) => (
            <div
              key={`${opt.id}-leg-${idx}`}
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#fafaf8] px-3.5 py-2.5 text-[12.5px]"
            >
              <div className="flex min-w-0 items-center gap-2.5">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-white shadow-2xs">
                  <ModeIcon mode={leg.mode} className="size-3.5 text-foreground" />
                </span>
                <div className="min-w-0">
                  <p className="font-medium text-foreground">
                    Leg {idx + 1}: {leg.mode.toUpperCase()} · {leg.route}
                    {leg.operator ? ` (${leg.operator})` : ""}
                  </p>
                  <p className="text-[11.5px] text-muted-foreground">
                    {[
                      leg.duration_text,
                      leg.departure_time && leg.arrival_time ? `${leg.departure_time} → ${leg.arrival_time}` : null,
                      leg.notes,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-3">
                <span className="font-medium tabular-nums text-foreground">
                  {leg.fare !== null && leg.fare !== undefined
                    ? money(leg.fare, leg.currency || opt.currency)
                    : "Fare N/A"}
                </span>
                {leg.booking_url && (
                  <a
                    href={leg.booking_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[12px] font-medium text-primary hover:underline"
                  >
                    Official link <ArrowUpRight className="size-3" />
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Explicit traveler actions (never auto-books) */}
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-black/[0.05] pt-3.5">
        {opt.booking_url && (
          <Button size="sm" asChild className="rounded-full bg-[#191919] text-white hover:bg-black">
            <a href={opt.booking_url} target="_blank" rel="noopener noreferrer">
              Open booking link <ArrowUpRight className="size-3.5" />
            </a>
          </Button>
        )}
        {opt.watch_rule && (
          <Button
            size="sm"
            variant="secondary"
            disabled={!hasRoom}
            loading={busyActionId === `watch:${opt.id}`}
            onClick={onWatch}
          >
            <Eye className="size-3.5" /> Watch fare
          </Button>
        )}
        <Button
          size="sm"
          variant="secondary"
          disabled={!hasRoom}
          loading={busyActionId === `share:${opt.id}`}
          onClick={onShare}
        >
          <Share2 className="size-3.5" /> Share to room
        </Button>
      </div>
    </Card>
  );
}

function ProviderStatusItem({ ps }: { ps: ProviderStatus }) {
  const ok = ps.status === "available";
  return (
    <div className="rounded-2xl border border-black/[0.06] bg-[#fafaf8] p-3.5 text-[12.5px]">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-foreground">{ps.provider}</span>
        {ok ? (
          <span className="inline-flex items-center gap-1 text-[11.5px] font-medium text-emerald-700">
            <CheckCircle2 className="size-3.5" /> Live
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-[11.5px] font-medium text-amber-700">
            <AlertTriangle className="size-3.5" /> {ps.status.replace("_", " ")}
          </span>
        )}
      </div>
      <p className="mt-1 text-muted-foreground">{ps.detail}</p>
      {ps.required_env_vars.length > 0 && (
        <p className="mt-1.5 font-mono text-[11px] text-foreground/80">
          Env: {ps.required_env_vars.join(", ")}
        </p>
      )}
    </div>
  );
}
