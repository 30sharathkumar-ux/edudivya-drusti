import { ArrowRight, Sparkles } from "lucide-react";
import Link from "next/link";
import { Logo } from "@/components/common";
import { HeroScene } from "@/components/landing/hero-scene";

const STEPS = [
  { title: "Create a room", body: "A private group for your family or friends. Invite them with a WhatsApp link." },
  { title: "Ask Divya Drishti", body: "In plain English or Hinglish. Divya Drishti turns it into a watch and confirms in the chat." },
  { title: "Decide together", body: "When something changes, Divya Drishti posts the numbers and sources. Everyone votes." },
];

const WATCHES = [
  { title: "Flight fares", body: "Route, date and a target price. Mark as booked to stop the watch.", badge: "SerpApi Flights" },
  { title: "Stocks", body: "NSE or BSE symbols, a % move or a price level, with a short explanation.", badge: "Google Finance" },
  { title: "Government jobs", body: "New notices from official domains only. Anything unconfirmed is flagged.", badge: "Official Web" },
];

export default function LandingPage() {
  return (
    <div className="relative min-h-dvh overflow-x-clip bg-background text-foreground">
      {/* Floating Pill Header matching reference image */}
      <header className="sticky top-5 z-40 px-4 sm:px-6">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between rounded-full border border-black/[0.07] bg-white/80 px-4 sm:px-6 shadow-[0_2px_16px_rgb(0_0_0/0.03)] backdrop-blur-md">
          <Logo />
          <nav className="flex items-center gap-1 sm:gap-7">
            <a href="#how" className="hidden text-[13.5px] text-muted-foreground transition hover:text-foreground sm:block">
              How it works
            </a>
            <a href="#watches" className="hidden text-[13.5px] text-muted-foreground transition hover:text-foreground sm:block">
              Watches
            </a>
            <div className="flex items-center gap-2">
              <Link
                href="/travel"
                className="inline-flex h-8 items-center rounded-full border border-black/[0.09] bg-transparent px-3.5 text-[13px] font-medium text-foreground transition hover:bg-black/5"
              >
                Travel Planner
              </Link>
              <Link
                href="/dashboard"
                className="inline-flex h-8 items-center rounded-full bg-[#191919] px-4 text-[13px] font-medium text-white shadow-xs transition hover:bg-black"
              >
                Open app
              </Link>
            </div>
          </nav>
        </div>
      </header>

      <main className="pb-28">
        {/* Hero Section */}
        <section className="relative overflow-hidden pt-16 sm:pt-24">
          {/* Warm Ambient Peach Radial Glow behind Hero */}
          <div className="pointer-events-none absolute left-1/2 top-[48%] -translate-x-1/2 -translate-y-1/2 -z-10 h-[420px] w-[640px] rounded-full bg-gradient-to-tr from-amber-100/50 via-orange-100/35 to-rose-50/20 blur-[120px]" />

          <div className="relative mx-auto max-w-5xl px-5 text-center sm:px-8">
            <h1 className="mx-auto max-w-5xl font-serif text-[48px] font-normal leading-[1.06] tracking-[-0.03em] text-[#191919] sm:text-[68px] md:text-[80px]">
              You live your life.
              <br />
              <span className="font-serif italic font-normal text-[#191919]">Divya Drishti keeps an eye.</span>
            </h1>

            <p className="mx-auto mt-6 max-w-xl text-[16px] sm:text-[18px] leading-relaxed text-[#666666]">
              An assistant in your family group chat that watches flight fares, stocks and government job notices, and tells everyone when something changes.
            </p>

            {/* Dark Pill CTA Button matching reference image */}
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <Link
                href="/dashboard"
                className="inline-flex items-center justify-center rounded-full bg-[#191919] px-8 py-3.5 text-[15px] font-medium text-white shadow-[0_2px_12px_rgb(0_0_0/0.12)] transition-all duration-200 hover:bg-black hover:scale-[1.02] active:scale-[0.98]"
              >
                Open app
              </Link>
              <Link
                href="/travel"
                className="inline-flex items-center justify-center rounded-full border border-black/[0.1] bg-white px-7 py-3.5 text-[15px] font-medium text-foreground shadow-2xs transition hover:bg-black/5"
              >
                Plan a trip
              </Link>
            </div>

            {/* Product illustration */}
            <div className="mt-16 sm:mt-20">
              <HeroScene />
            </div>
          </div>
        </section>

        {/* How it works Section */}
        <section id="how" className="mt-24 border-t border-border/80">
          <div className="mx-auto max-w-5xl px-5 py-24 sm:px-8">
            <div className="max-w-xl">
              <p className="text-[12.5px] font-medium uppercase tracking-wider text-muted-foreground">Workflow</p>
              <h2 className="mt-2 font-serif text-[34px] font-normal leading-tight tracking-[-0.025em] text-[#191919] sm:text-[44px]">
                Not a chatbot. A watcher that reports to your group.
              </h2>
            </div>

            <ol className="mt-14 grid gap-6 md:grid-cols-3">
              {STEPS.map((s, i) => (
                <li
                  key={s.title}
                  className="group rounded-[20px] border border-black/[0.06] bg-surface p-7 shadow-[0_1px_3px_rgb(0_0_0/0.02)] transition duration-200 hover:shadow-[0_4px_20px_rgb(0_0_0/0.05)]"
                >
                  <span className="inline-flex size-7 items-center justify-center rounded-full bg-black/[0.04] text-[12px] font-medium tabular-nums text-foreground">
                    0{i + 1}
                  </span>
                  <h3 className="mt-4 text-[17px] font-semibold text-foreground">{s.title}</h3>
                  <p className="mt-2 text-[14.5px] leading-relaxed text-muted-foreground">{s.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Watches Section */}
        <section id="watches" className="border-t border-border/80">
          <div className="mx-auto max-w-5xl px-5 py-24 sm:px-8">
            <div className="max-w-xl">
              <p className="text-[12.5px] font-medium uppercase tracking-wider text-muted-foreground">Coverage</p>
              <h2 className="mt-2 font-serif text-[34px] font-normal leading-tight tracking-[-0.025em] text-[#191919] sm:text-[44px]">
                What Divya Drishti watches
              </h2>
            </div>

            <div className="mt-14 grid gap-6 md:grid-cols-3">
              {WATCHES.map((w) => (
                <div
                  key={w.title}
                  className="rounded-[20px] border border-black/[0.06] bg-surface p-7 shadow-[0_1px_3px_rgb(0_0_0/0.02)] transition duration-200 hover:shadow-[0_4px_20px_rgb(0_0_0/0.05)]"
                >
                  <span className="inline-flex rounded-full bg-black/[0.04] px-2.5 py-0.5 text-[11.5px] font-medium text-muted-foreground">
                    {w.badge}
                  </span>
                  <h3 className="mt-3 text-[17px] font-semibold text-foreground">{w.title}</h3>
                  <p className="mt-2 text-[14.5px] leading-relaxed text-muted-foreground">{w.body}</p>
                </div>
              ))}
            </div>

            <p className="mt-8 max-w-xl text-[14.5px] leading-relaxed text-muted-foreground">
              Every alert links to its source. If a check fails or a notice can&apos;t be confirmed, Divya Drishti says so instead of guessing.
            </p>
          </div>
        </section>

        {/* Bottom CTA Section */}
        <section className="border-t border-border/80">
          <div className="mx-auto max-w-5xl px-5 py-24 text-center sm:px-8">
            <h2 className="font-serif text-[38px] font-normal tracking-[-0.025em] text-[#191919] sm:text-[54px]">
              Stop refreshing. <span className="font-serif italic text-[#191919]">Start a room.</span>
            </h2>
            <p className="mx-auto mt-4 max-w-md text-[15.5px] text-muted-foreground">
              Bring Divya Drishti into your private circle and let everyone vote on real flight drops, stock moves, and notifications.
            </p>
            <div className="mt-8 flex justify-center">
              <Link
                href="/dashboard"
                className="inline-flex items-center justify-center gap-2 rounded-full bg-[#191919] px-8 py-3.5 text-[15px] font-medium text-white shadow-[0_2px_12px_rgb(0_0_0/0.12)] transition hover:bg-black hover:scale-[1.02]"
              >
                Open Divya Drishti <ArrowRight className="size-4" />
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* Floating Bottom Pill Dock matching reference image */}
      <div className="fixed bottom-5 inset-x-0 z-30 pointer-events-none flex justify-center px-4">
        <div className="pointer-events-auto flex items-center gap-3 rounded-full border border-black/[0.08] bg-white/90 px-4 py-2 text-[12.5px] text-[#444] shadow-[0_4px_24px_rgb(0_0_0/0.07)] backdrop-blur-md">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-foreground">Divya Drishti</span>
            <span className="text-zinc-300">/</span>
            <span className="text-muted-foreground">Group Chat Agent</span>
          </div>
          <div className="h-3 w-px bg-zinc-200" />
          <div className="flex items-center gap-1.5 text-xs text-emerald-700 font-medium">
            <span className="size-2 rounded-full bg-emerald-500 animate-pulse" />
            Live Provider Checks
          </div>
        </div>
      </div>

      {/* Clean Minimal Footer */}
      <footer className="border-t border-border/80 bg-surface/50">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-3 px-5 py-8 text-[13px] text-subtle sm:flex-row sm:px-8">
          <Logo />
          <p>You live your life. Divya Drishti keeps an eye.</p>
        </div>
      </footer>
    </div>
  );
}
