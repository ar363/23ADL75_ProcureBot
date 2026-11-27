import { useEffect, useState } from "react"
import { ArrowRight, ExternalLink, Factory, PackageCheck, ShieldCheck, Sparkles, Star, Truck } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { BorderBeam } from "@/components/ui/border-beam"

export interface Supplier {
  id: string
  name: string
  short: string
  city: string
  tagline: string
  color: string
  accent: string
  rating: number
  parts: number
  in_stock: number
  lead: string
  url: string
  orders: number
}

export interface PlacedOrder {
  id: string
  placed: string
  po_ref: string
  total: number
  eta: string
  status: string
  supplier: string
  supplier_name: string
  lines: { name: string; qty: number }[]
}

export const inr = (v: number) => "₹" + v.toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 })

export const EXAMPLES = [
  "Order 200 M8x30 stainless steel bolts by next Friday, and 4 bearings 6205 ASAP",
  "We need 6 inductive proximity sensors M12 and 2 SMPS 24V 5A power supplies, cheapest option",
  "Buy 10 AC servo motors 750W for the new line",
  "Order some motors",
]

function ConnectionMap({ suppliers }: { suppliers: Supplier[] }) {
  return (
    <div className="relative mx-auto flex max-w-xl items-center justify-between gap-6 py-2">
      <div className="z-10 flex flex-col items-center gap-2">
        <span className="flex size-14 items-center justify-center rounded-2xl bg-foreground text-background shadow-lg">
          <Sparkles className="size-6" />
        </span>
        <span className="text-xs font-semibold">ProcureBot</span>
      </div>
      <svg className="absolute inset-x-16 top-7 h-[calc(100%-40px)] w-[calc(100%-128px)]" preserveAspectRatio="none" viewBox="0 0 100 40">
        {suppliers.map((s, i) => {
          const y = suppliers.length === 1 ? 0 : (i / (suppliers.length - 1)) * 40 - 20
          return (
            <path key={s.id} d={`M0 0 C 40 0, 60 ${y}, 100 ${y}`} transform="translate(0 0)" fill="none" stroke={s.color}
              strokeWidth="0.6" strokeDasharray="2 2" className="[animation:dash_1.2s_linear_infinite]" vectorEffect="non-scaling-stroke"
              style={{ strokeWidth: 2 }} />
          )
        })}
      </svg>
      <div className="z-10 flex flex-col gap-4">
        {suppliers.map((s) => (
          <div key={s.id} className="flex items-center gap-2.5 rounded-xl border bg-card px-3 py-2 shadow-sm">
            <span className="flex size-8 items-center justify-center rounded-lg text-[11px] font-bold text-white" style={{ background: s.color }}>
              {s.short}
            </span>
            <div className="text-xs">
              <div className="font-semibold">{s.name}</div>
              <div className="flex items-center gap-1 text-emerald-600"><span className="size-1.5 rounded-full bg-emerald-500" /> connected</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export function Home({
  suppliers,
  limit,
  onRun,
}: {
  suppliers: Supplier[]
  limit: number
  onRun: (req: string) => void
}) {
  const [req, setReq] = useState(EXAMPLES[0])
  const [orders, setOrders] = useState<PlacedOrder[]>([])
  useEffect(() => {
    fetch("/api/procure/orders").then((r) => r.json()).then(setOrders)
  }, [])

  return (
    <div className="relative min-h-[calc(100vh-57px)] overflow-hidden">
      <div className="bg-grid pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_70%_55%_at_50%_0%,#000_40%,transparent_100%)]" />
      <div className="relative mx-auto grid max-w-[1400px] gap-8 px-6 py-10 lg:grid-cols-[1fr_380px]">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border bg-background/80 px-3 py-1 text-xs font-medium text-muted-foreground shadow-xs">
            <Factory className="size-3.5 text-violet-600" /> Autonomous procurement for manufacturing
          </div>
          <h1 className="mt-5 max-w-3xl text-balance text-4xl font-semibold tracking-tight sm:text-[52px] sm:leading-[1.05]">
            Tell it what you need.{" "}
            <span className="bg-gradient-to-r from-[var(--gradient-1)] via-[#8b6cf0] to-[var(--gradient-3)] bg-clip-text text-transparent">
              It buys it for you.
            </span>
          </h1>
          <p className="mt-4 max-w-2xl text-[17px] leading-relaxed text-muted-foreground">
            ProcureBot reads your request, compares every connected supplier, follows your purchasing policy, and places
            the order on the supplier's own website, while you watch it work.
          </p>

          <Card className="relative mt-8 overflow-hidden rounded-2xl p-5 shadow-lg">
            <BorderBeam size={260} duration={10} colorFrom="#6b8cff" colorTo="#e879c6" />
            <textarea
              rows={3}
              value={req}
              onChange={(e) => setReq(e.target.value)}
              placeholder="e.g. Order 200 M8 stainless bolts by Friday…"
              className="w-full resize-none bg-transparent text-lg leading-relaxed outline-none placeholder:text-muted-foreground"
            />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {EXAMPLES.slice(1).map((e) => (
                <button key={e} onClick={() => setReq(e)}
                  className="rounded-full border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground">
                  {e}
                </button>
              ))}
              <Button size="lg" className="ml-auto gap-2" disabled={!req.trim()} onClick={() => onRun(req)}>
                Let ProcureBot handle it <ArrowRight className="size-4" />
              </Button>
            </div>
          </Card>

          <div className="mt-10 grid gap-3 sm:grid-cols-3">
            {[
              { icon: Truck, t: "Compares suppliers", d: "Price breaks, stock and delivery dates across every connected site." },
              { icon: ShieldCheck, t: "Follows policy", d: `Orders above ${inr(limit)} wait for your approval.` },
              { icon: PackageCheck, t: "Verifies every order", d: "Re-opens the supplier's order list to confirm it went through." },
            ].map((f) => (
              <Card key={f.t} className="rounded-xl p-4 shadow-xs">
                <f.icon className="size-5 text-violet-600" />
                <div className="mt-2 text-sm font-semibold">{f.t}</div>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{f.d}</p>
              </Card>
            ))}
          </div>
        </div>

        <aside className="space-y-4">
          <Card className="rounded-2xl p-5 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-sm font-semibold">Connected suppliers</span>
              <span className="text-xs text-muted-foreground">{suppliers.length} live</span>
            </div>
            <ConnectionMap suppliers={suppliers} />
            <div className="mt-4 space-y-2">
              {suppliers.map((s) => (
                <a key={s.id} href={s.url} target="_blank" rel="noreferrer"
                  className="flex items-center gap-3 rounded-xl border p-3 transition-colors hover:bg-muted/50">
                  <span className="flex size-9 items-center justify-center rounded-lg text-[11px] font-bold text-white" style={{ background: s.color }}>{s.short}</span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">{s.name}</div>
                    <div className="text-[11.5px] text-muted-foreground">
                      {s.city} · {s.parts} parts · {s.lead} · <Star className="inline size-3 -translate-y-px fill-amber-400 text-amber-400" /> {s.rating}
                    </div>
                  </div>
                  <ExternalLink className="size-3.5 text-muted-foreground" />
                </a>
              ))}
            </div>
          </Card>
          <Card className="rounded-2xl p-5 shadow-sm">
            <div className="mb-3 text-sm font-semibold">Recent purchase orders</div>
            {orders.length === 0 ? (
              <p className="text-xs text-muted-foreground">No orders yet. Your first one will show up here.</p>
            ) : (
              <ul className="space-y-2">
                {orders.slice(0, 6).map((o) => (
                  <li key={o.id} className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs">
                    <div className="min-w-0">
                      <div className="font-medium">{o.id} <span className="text-muted-foreground">· {o.supplier_name}</span></div>
                      <div className="truncate text-muted-foreground">{o.lines.map((l) => `${l.qty} × ${l.name}`).join(", ")}</div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="font-semibold tabular-nums">{inr(o.total)}</div>
                      <div className="text-emerald-600">{o.status}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </aside>
      </div>
    </div>
  )
}
