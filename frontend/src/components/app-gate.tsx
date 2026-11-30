"use client";

import { Loader2 } from "lucide-react";
import { AlertNotifier } from "@/components/alerts/alert-notifier";
import { AppShell } from "@/components/app-shell";
import { LogoMark } from "@/components/common";
import { RoomsProvider } from "@/components/rooms/rooms-context";

export function Splash() {
  return (
    <div className="grid h-dvh place-items-center">
      <div className="flex flex-col items-center gap-3 text-sm text-muted-foreground">
        <LogoMark className="size-10" />
        <Loader2 className="size-4 animate-spin" />
      </div>
    </div>
  );
}

export function AppGate({ children }: { children: React.ReactNode }) {
  return (
    <RoomsProvider>
      <AlertNotifier />
      <AppShell>{children}</AppShell>
    </RoomsProvider>
  );
}
