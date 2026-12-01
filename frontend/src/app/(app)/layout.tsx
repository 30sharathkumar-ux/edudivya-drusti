import { Suspense, type ReactNode } from "react";
import { AppGate, Splash } from "@/components/app-gate";

// Rooms and the shell are client-side, so they stream in under Suspense.
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<Splash />}>
      <AppGate>{children}</AppGate>
    </Suspense>
  );
}
