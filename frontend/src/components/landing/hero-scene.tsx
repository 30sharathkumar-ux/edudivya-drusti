import { ArrowUp, Check, ShieldCheck } from "lucide-react";
import { NazarAvatar } from "@/components/common";
import { Tilt3D } from "@/components/ui/tilt";

/** Product illustration in a gentle 3D perspective. Labeled "Example"; not live data. */
export function HeroScene() {
  return (
    <div className="relative mx-auto w-full max-w-[880px]">
      <div className="absolute inset-x-12 -bottom-8 h-28 rounded-[50%] bg-black/8 blur-3xl" aria-hidden />
      <Tilt3D max={4} glare={false}>
        <div className="preserve-3d [transform:rotateX(10deg)] [transform-origin:50%_100%]">
          <div className="overflow-hidden rounded-[24px] border border-black/[0.08] bg-white shadow-[0_24px_64px_-20px_rgba(0,0,0,0.1)]">
            {/* window header */}
            <div className="flex items-center justify-between border-b border-border/80 px-6 py-4 bg-muted/30">
              <div className="flex items-center gap-3">
                <div className="flex gap-1.5">
                  <span className="size-2.5 rounded-full bg-black/15" />
                  <span className="size-2.5 rounded-full bg-black/15" />
                  <span className="size-2.5 rounded-full bg-black/15" />
                </div>
                <div className="text-left ml-2">
                  <p className="text-[13.5px] font-semibold text-foreground">Sharma Family Group</p>
                  <p className="text-[11.5px] text-muted-foreground">5 members · 3 active</p>
                </div>
              </div>
              <span className="rounded-full bg-black/[0.04] px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground">
                Illustrative example
              </span>
            </div>

            <div className="grid gap-0 md:grid-cols-[1fr_270px]">
              {/* conversation */}
              <div className="space-y-4 p-6 text-left">
                <div className="flex justify-end">
                  <p className="max-w-[80%] rounded-[18px] rounded-br-[4px] bg-[#191919] px-4 py-2.5 text-[13.5px] leading-relaxed text-white shadow-xs">
                    @DivyaDrishti Bangalore se Patna 4 Dec ka flight 6000 se kam ho toh batao.
                  </p>
                </div>
                <div className="flex items-end gap-2.5">
                  <NazarAvatar className="size-7" />
                  <p className="max-w-[80%] rounded-[18px] rounded-bl-[4px] bg-muted/80 px-4 py-2.5 text-[13.5px] leading-relaxed text-foreground">
                    Watch activated. I&apos;ll monitor Bangalore → Patna for 4 Dec. Target ₹6,000.
                  </p>
                </div>

                {/* Sourced alert card */}
                <div className="ml-9 max-w-[400px] rounded-[18px] border border-black/[0.07] bg-[#fcfcfb] p-4.5 shadow-xs">
                  <div className="flex items-center gap-2 text-[12px] text-muted-foreground">
                    <span className="font-semibold text-foreground">Divya Drishti</span> · Flight Alert · just now
                    <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                      <ShieldCheck className="size-3 text-emerald-600" /> Verified
                    </span>
                  </div>
                  <p className="mt-2.5 text-[15px] font-semibold text-foreground">Flight price dropped</p>
                  <div className="mt-2 flex items-baseline gap-3">
                    <span className="text-[26px] font-semibold tracking-[-0.03em] text-[#191919] tabular-nums">₹5,640</span>
                    <span className="text-[13px] text-muted-foreground">
                      <span className="line-through">₹6,800</span> · <span className="font-medium text-emerald-700">↓ 17%</span>
                    </span>
                  </div>
                  <div className="mt-3.5 inline-flex rounded-full bg-black/[0.04] p-1 text-[12px] font-medium">
                    <span className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-foreground shadow-[0_1px_3px_rgb(0_0_0/0.08)]">
                      <Check className="size-3 text-emerald-600" /> Yes 2
                    </span>
                    <span className="px-3 py-1 text-muted-foreground">No 0</span>
                    <span className="px-3 py-1 text-muted-foreground">Wait 1</span>
                  </div>
                  <p className="mt-2 text-[11.5px] text-muted-foreground">Mummy and Papa voted Yes</p>
                </div>

                <div className="flex items-center gap-2 rounded-full border border-black/[0.1] bg-white py-1.5 pl-4 pr-1.5 text-[13px] text-muted-foreground shadow-xs">
                  Message, or type @DivyaDrishti
                  <span className="ml-auto grid size-7 place-items-center rounded-full bg-[#191919] text-white">
                    <ArrowUp className="size-3.5" />
                  </span>
                </div>
              </div>

              {/* side panel */}
              <div className="hidden space-y-1.5 border-l border-border/80 bg-muted/15 p-4 text-left md:block">
                <p className="px-2 pb-1 text-[11.5px] font-semibold uppercase tracking-wider text-muted-foreground">Active Watches</p>
                {[
                  ["BLR → PAT", "₹5,640", "Below ₹6,000", "IndiGo / SerpApi"],
                  ["TATAMOTORS", "₹688.05", "Moves > 3%", "NSE / Finance"],
                  ["SSC CGL", "1 notice", "ssc.gov.in", "Official Web"],
                ].map(([t, v, s, p]) => (
                  <div key={t} className="rounded-[14px] border border-black/[0.04] bg-white p-3 shadow-xs">
                    <div className="flex justify-between text-[13px]">
                      <span className="font-medium text-foreground">{t}</span>
                      <span className="font-semibold tabular-nums text-foreground">{v}</span>
                    </div>
                    <p className="mt-0.5 text-[11.5px] text-muted-foreground">{s}</p>
                    <p className="mt-1 text-[10.5px] font-medium text-emerald-700">{p}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </Tilt3D>
    </div>
  );
}
