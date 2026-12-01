"use client";

import { useEffect, useState } from "react";
import { env } from "@/lib/env";

interface HealthSummary {
  status: string;
  providers?: Record<string, string>;
}

/** Displays live backend provider readiness on the landing dock without fabricating status. */
export function ProviderStatusPill() {
  const [health, setHealth] = useState<HealthSummary | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    fetch(`${env.apiUrl}/api/v1/health`, { headers: { Accept: "application/json" } })
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
      .then((data: HealthSummary) => {
        if (active) {
          setHealth(data);
          setFailed(false);
        }
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, []);

  if (failed) {
    return (
      <div className="flex items-center gap-1.5 text-xs font-medium text-amber-700">
        <span className="size-2 rounded-full bg-amber-500" />
        Backend offline
      </div>
    );
  }

  if (!health?.providers) {
    return (
      <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        <span className="size-2 rounded-full bg-zinc-400 animate-pulse" />
        Checking providers…
      </div>
    );
  }

  const ready = Object.entries(health.providers)
    .filter(([, v]) => v === "configured" || v === "enabled")
    .map(([k]) => k);

  return (
    <div className="flex items-center gap-1.5 text-xs font-medium text-emerald-700">
      <span className="size-2 rounded-full bg-emerald-500" />
      <span>{ready.length} providers ready</span>
    </div>
  );
}
