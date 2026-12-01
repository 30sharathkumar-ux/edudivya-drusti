import { Suspense, type ReactNode } from "react";
import { Splash } from "@/components/app-gate";

export default function JoinLayout({ children }: { children: ReactNode }) {
  return <Suspense fallback={<Splash />}>{children}</Suspense>;
}
