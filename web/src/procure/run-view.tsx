import { useEffect, useRef, useState } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import {
  AlertTriangle,
  BadgeCheck,
  Brain,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Gauge,
  Loader2,
  Lock,
  MessageCircleQuestion,
  PackageCheck,
  Plus,
  RotateCw,
  Search,
  ShieldAlert,
  ShoppingCart,
  Sparkles,
  type LucideIcon,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { BorderBeam } from "@/components/ui/border-beam"
import { cn } from "@/lib/utils"
import { inr, type Supplier } from "./home"
import { P_ORDER, type Entry, type PAgent, type PState } from "./use-procure"

export const P_AGENTS: Record<PAgent, { name: string; role: string; icon: LucideIcon; color: string; soft: string }> = {
  interpreter: { name: "Interpreter", role: "Understands the request", icon: Brain, color: "#6d5bd0", soft: "#f1efff" },
  sourcing: { name: "Sourcing", role: "Compares suppliers", icon: Search, color: "#0b84c6", soft: "#eaf6fd" },
  buyer: { name: "Buyer", role: "Places the order", icon: ShoppingCart, color: "#d97706", soft: "#fff6e6" },
  checker: { name: "Checker", role: "Verifies the order", icon: BadgeCheck, color: "#0f9f6e", soft: "#e8f8f1" },
  reporter: { name: "Reporter", role: "Sums it up", icon: ClipboardList, color: "#d0417f", soft: "#fdeef5" },
}

/* ───────────────────────── the VM window ───────────────────────── */

function VMWindow({ state, suppliers }: { state: PState; suppliers: Supplier[] }) {
  const sup = (id: string) => suppliers.find((s) => s.id === id)
  const url = state.tab ? state.urls[state.tab] ?? "" : ""
  const live = state.status === "running"
  return (
    // The screen is sized first: the largest 16:9 frame that fits the viewport height (minus header, padding and
    // the 64px of window chrome), never wider than the space left after a 320px sidebar.
    <div className="flex flex-col overflow-hidden rounded-xl border border-neutral-800 bg-neutral-900 shadow-2xl"
      style={{ width: "min(calc((100vh - 57px - 24px - 64px) * 16 / 9), calc(100vw - 24px - 12px - 320px))" }}>
      {/* title bar + tabs in one row */}
      <div className="flex h-9 items-end gap-1 bg-neutral-900 pl-3 pr-2">
        <div className="mb-3 mr-2 flex gap-1.5">
          <span className="size-2.5 rounded-full bg-[#ff5f57]" />
          <span className="size-2.5 rounded-full bg-[#febc2e]" />
          <span className="size-2.5 rounded-full bg-[#28c840]" />
        </div>
        {state.tabs.length === 0 && <div className="rounded-t-md bg-neutral-100 px-3 py-1.5 text-[11px] text-neutral-500">New tab</div>}
        {state.tabs.map((t) => {
          const s = sup(t)
          const active = t === state.tab
          return (
            <div key={t} className={cn("flex max-w-52 items-center gap-1.5 rounded-t-md px-3 py-1.5 text-[11.5px] transition-colors",
              active ? "bg-neutral-100 text-neutral-900" : "bg-neutral-800 text-neutral-400")}>
              <span className="flex size-3.5 items-center justify-center rounded-sm text-[7px] font-bold text-white" style={{ background: s?.color }}>{s?.short?.[0]}</span>
              <span className="truncate">{s?.name ?? t}</span>
            </div>
          )
        })}
        <span className="mb-2 ml-auto hidden font-mono text-[10.5px] text-neutral-500 xl:inline">procurebot-vm-01 · Chromium · 1280×720</span>
        <span className={cn("mb-2 ml-3 flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wider",
          live ? "bg-red-500/15 text-red-400" : "bg-neutral-700/60 text-neutral-400")}>
          <span className={cn("size-1.5 rounded-full", live ? "animate-pulse bg-red-500" : "bg-neutral-500")} /> {live ? "LIVE" : "IDLE"}
        </span>
      </div>
      {/* address bar */}
      <div className="flex h-7 items-center gap-2 bg-neutral-100 px-2.5">
        <ChevronLeft className="size-3.5 text-neutral-400" />
        <ChevronRight className="size-3.5 text-neutral-400" />
        <RotateCw className="size-3 text-neutral-400" />
        <div className="flex h-5 flex-1 items-center gap-1.5 rounded-full bg-white px-2.5 font-mono text-[11px] text-neutral-600 ring-1 ring-neutral-200">
          <Lock className="size-2.5 text-emerald-600" />
          <span className="truncate">{url || "about:blank"}</span>
        </div>
      </div>
      {/* screen: exactly 16:9, frames fill it edge to edge */}
      <div className="relative aspect-video w-full bg-white">
        {state.frame ? (
          <img src={`data:image/jpeg;base64,${state.frame}`} className="absolute inset-0 size-full object-cover object-top" alt="Live browser" />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-3 bg-neutral-50 text-sm text-neutral-500">
            <Loader2 className="size-5 animate-spin" />
            {state.status === "running" ? "Agents are planning. The browser opens when sourcing starts…" : "Browser idle"}
          </div>
        )}
        {state.action && (
          <div className="pointer-events-none absolute inset-x-0 bottom-4 flex justify-center">
            <div key={state.action} className="flex animate-fade-in items-center gap-2 rounded-full bg-neutral-900/85 px-4 py-2 text-[13px] font-medium text-white shadow-xl backdrop-blur">
              {live ? <span className="size-2 animate-pulse rounded-full bg-violet-400" /> : <Check className="size-3.5 text-emerald-400" />}
              {state.action}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

/* ───────────────────────── feed blocks ───────────────────────── */

const md = (t: string) => <ReactMarkdown remarkPlugins={[remarkGfm]}>{t}</ReactMarkdown>

function looksLikeJson(t: string) {
  const s = t.trim().replace(/^```(json)?/, "")
  return s.startsWith("{")
}

function Block({ e, respond }: { e: Entry; respond: (q: string, a: string) => void }) {
  const a = P_AGENTS[e.agent]
  const [text, setText] = useState("")
  switch (e.kind) {
    case "header":
      return (
        <div className="flex items-center gap-2.5 pt-2">
          <span className="flex size-7 items-center justify-center rounded-lg" style={{ background: a.soft, color: a.color }}>
            <a.icon className="size-4" />
          </span>
          <span className="text-sm font-semibold">{a.name}</span>
          {e.title && <span className="truncate text-xs text-muted-foreground">· {e.title}</span>}
        </div>
      )
    case "gen":
      if (!e.text.trim()) return null
      return looksLikeJson(e.text) ? (
        <pre className="scroll-thin max-h-40 overflow-auto rounded-lg border bg-neutral-50 px-3 py-2 font-mono text-[11.5px] leading-relaxed text-neutral-600">
          {e.text.replace(/```(json)?/g, "").trim()}
          {e.open && <span className="ml-0.5 inline-block h-3 w-1.5 animate-pulse bg-violet-500 align-middle" />}
        </pre>
      ) : (
        <div className="prose prose-sm prose-neutral max-w-none text-[13.5px] leading-relaxed prose-p:my-1 prose-ul:my-1 prose-li:my-0.5">
          {md(e.text.replace(/^CHOICE:.*$/m, "").replace(/^REASON:\s*/m, ""))}
          {e.open && <span className="inline-block h-3.5 w-1.5 animate-pulse rounded-sm bg-violet-500 align-middle" />}
        </div>
      )
    case "items":
      return (
        <div className="overflow-hidden rounded-xl border">
          <div className="flex items-center justify-between border-b bg-muted/50 px-3 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
            <span>Requirements understood</span>
            {e.items.some((i) => i.triage) && <span className="normal-case tracking-normal text-sky-700">priority &amp; urgency by Laya decision model</span>}
          </div>
          <table className="w-full text-[12.5px]">
            <tbody>
              {e.items.map((it, i) => (
                <tr key={i} className="border-b last:border-0">
                  <td className="px-3 py-2 font-medium">{it.quantity} × {it.part}</td>
                  <td className="px-3 py-2 text-muted-foreground">{it.need_by ? `by ${it.need_by}` : "no deadline"}</td>
                  <td className="px-3 py-2">
                    <span className="rounded-full bg-violet-50 px-2 py-0.5 text-[11px] text-violet-700">
                      {it.priority}{it.triage && ` ${Math.round(Math.max(...Object.values(it.triage.priority_probs)) * 100)}%`}
                    </span>
                    {it.triage && (
                      <span className={cn("ml-1 rounded-full px-2 py-0.5 text-[11px]", it.triage.urgent > 0.6 ? "bg-red-50 text-red-700" : "bg-muted text-muted-foreground")}>
                        urgency {Math.round(it.triage.urgent * 100)}%
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">{it.max_unit_price ? `≤ ${inr(Number(it.max_unit_price))}` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case "status":
      return <div className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="size-3 animate-spin" /> {e.text}</div>
    case "offers":
      return (
        <div className="overflow-hidden rounded-xl border shadow-xs">
          <div className="border-b bg-muted/50 px-3 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
            Offers for {e.item.quantity} × {e.item.part}
          </div>
          <table className="w-full text-[12.5px]">
            <thead className="text-[11px] text-muted-foreground">
              <tr className="border-b"><th className="px-3 py-1.5 text-left font-medium">Supplier</th><th className="px-2 text-right font-medium">Unit</th>
                <th className="px-2 text-right font-medium">Total</th><th className="px-2 text-right font-medium">Delivery</th><th className="px-3 text-left font-medium">Checks</th></tr>
            </thead>
            <tbody>
              {e.offers.map((o) => (
                <tr key={o.supplier} className={cn("border-b last:border-0", e.choice === o.supplier && "bg-emerald-50/70")}>
                  <td className="px-3 py-2 font-medium">{e.choice === o.supplier && <CheckCircle2 className="mr-1 inline size-3.5 -translate-y-px text-emerald-600" />}{o.supplier_name}</td>
                  {o.found ? (
                    <>
                      <td className="px-2 text-right tabular-nums">{inr(o.unit_price!)}</td>
                      <td className="px-2 text-right font-semibold tabular-nums">{inr(o.total!)}</td>
                      <td className="px-2 text-right tabular-nums">{o.delivery_days}d</td>
                      <td className="px-3 text-[11px]">
                        <span className={o.meets_deadline ? "text-emerald-700" : "text-red-600"}>{o.meets_deadline ? "✓ deadline" : "✗ deadline"}</span>{" "}
                        <span className={o.within_budget ? "text-emerald-700" : "text-red-600"}>{o.within_budget ? "✓ budget" : "✗ budget"}</span>{" "}
                        <span className="text-muted-foreground">stock {o.stock}</span>
                      </td>
                    </>
                  ) : (
                    <td colSpan={4} className="px-2 py-2 text-muted-foreground">No matching part{(o as { note?: string }).note ? ` (${(o as { note?: string }).note})` : ""}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case "decision":
      return e.probs ? (
        <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-[11.5px] font-medium text-sky-800">
            <Gauge className="size-3.5" /> Supplier decision scores · single-token (Jev-style) on the local LLM
          </div>
          {Object.entries(e.probs).sort((x, y) => y[1] - x[1]).map(([k, p]) => (
            <div key={k} className="mb-1.5 flex items-center gap-2 text-xs">
              <span className="w-40 truncate">{e.names?.[k] ?? k}</span>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-white ring-1 ring-sky-100">
                <div className="h-full rounded-full transition-all duration-700" style={{ width: `${Math.max(p * 100, 1)}%`, background: k === e.choice.supplier ? "#0b84c6" : "#cbd5e1" }} />
              </div>
              <span className="w-12 text-right font-mono tabular-nums">{(p * 100).toFixed(p > 0.999 || p < 0.001 ? 2 : 1)}%</span>
            </div>
          ))}
        </div>
      ) : null
    case "order":
      return (
        <div className="relative overflow-hidden rounded-xl border border-amber-200 bg-amber-50/60 p-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-900"><PackageCheck className="size-4" /> Order {e.order.id} placed</div>
          <div className="mt-1 text-xs text-amber-900/80">
            {e.order.qty} × {e.order.name} · {e.order.supplier_name} · <b>{inr(e.order.total!)}</b> · PO {e.order.po} · arrives {e.order.arrives}
          </div>
        </div>
      )
    case "verify":
      return (
        <div className={cn("rounded-xl border p-3.5", e.ok ? "border-emerald-200 bg-emerald-50/60" : "border-red-200 bg-red-50")}>
          <div className={cn("flex items-center gap-2 text-sm font-semibold", e.ok ? "text-emerald-800" : "text-red-700")}>
            {e.ok ? <CheckCircle2 className="size-4" /> : <AlertTriangle className="size-4" />} {e.ok ? "Verified on the supplier's site" : "Verification failed"}
          </div>
          <ul className="mt-1.5 space-y-0.5 text-xs text-foreground/75">
            {e.checks.map((c) => <li key={c} className="flex gap-1.5"><Check className="mt-0.5 size-3 shrink-0 text-emerald-600" /> {c}</li>)}
          </ul>
        </div>
      )
    case "note":
      return <div className="rounded-lg bg-muted/60 px-3 py-2 text-xs text-muted-foreground">{e.text}</div>
    case "ask":
      return (
        <div className={cn("relative overflow-hidden rounded-xl border-2 p-4", e.askKind === "approval" ? "border-amber-300 bg-amber-50" : "border-violet-300 bg-violet-50")}>
          {!e.answer && <BorderBeam size={120} duration={4} colorFrom={e.askKind === "approval" ? "#f59e0b" : "#8b5cf6"} colorTo="#fff" />}
          <div className="flex items-center gap-2 text-sm font-semibold">
            {e.askKind === "approval" ? <ShieldAlert className="size-4 text-amber-600" /> : <MessageCircleQuestion className="size-4 text-violet-600" />}
            {e.askKind === "approval" ? "Manager approval needed" : "ProcureBot has a question"}
          </div>
          <p className="mt-1.5 text-[13px] leading-relaxed">{e.text}</p>
          {e.answer ? (
            <div className="mt-2 text-xs font-medium text-muted-foreground">Answered: <span className="text-foreground">{e.answer}</span></div>
          ) : e.options.length ? (
            <div className="mt-3 flex gap-2">
              {e.options.map((o, i) => (
                <Button key={o} size="sm" variant={i === 0 ? "default" : "outline"} onClick={() => respond(e.qid, o)}>{o}</Button>
              ))}
            </div>
          ) : (
            <form className="mt-3 flex gap-2" onSubmit={(ev) => { ev.preventDefault(); if (text.trim()) respond(e.qid, text) }}>
              <input autoFocus value={text} onChange={(ev) => setText(ev.target.value)} placeholder="Type your answer…"
                className="h-9 flex-1 rounded-md border bg-white px-3 text-sm outline-none focus:ring-2 focus:ring-violet-300" />
              <Button size="sm" type="submit">Send</Button>
            </form>
          )}
        </div>
      )
    case "error":
      return <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 font-mono text-xs text-red-700">{e.text}</div>
  }
}

/* ───────────────────────── run view ───────────────────────── */

export function RunView({
  state,
  elapsed,
  request,
  suppliers,
  respond,
  onNew,
}: {
  state: PState
  elapsed: number
  request: string
  suppliers: Supplier[]
  respond: (q: string, a: string) => void
  onNew: () => void
}) {
  const feed = useRef<HTMLDivElement>(null)
  const last = state.entries[state.entries.length - 1]
  const size = last ? (last.kind === "gen" ? last.text.length : last.id) : 0
  useEffect(() => {
    const el = feed.current
    if (el) el.scrollTop = el.scrollHeight
  }, [state.entries.length, size])

  const total = state.orders.reduce((s, o) => s + (o.total ?? 0), 0)

  return (
    <div className="flex h-[calc(100vh-57px)] items-start gap-3 bg-muted/30 p-3">
      {/* browser: two thirds of the screen */}
      <VMWindow state={state} suppliers={suppliers} />

      {/* sidebar: request, crew progress, activity */}
      <aside className="flex h-full min-h-0 min-w-[320px] flex-1 flex-col overflow-hidden rounded-xl border bg-card shadow-xs">
        <div className="border-b px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Request</span>
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs tabular-nums text-muted-foreground">{elapsed.toFixed(1)}s</span>
              <Button variant="outline" size="sm" className="h-7 gap-1 px-2 text-xs" onClick={onNew} disabled={state.status === "running"}>
                <Plus className="size-3" /> New
              </Button>
            </div>
          </div>
          <p className="mt-1 line-clamp-2 text-sm font-medium leading-snug">“{request}”</p>
          <div className="mt-3 grid grid-cols-5 gap-1">
            {P_ORDER.map((k) => {
              const a = P_AGENTS[k]
              const st = state.agentStatus[k]
              return (
                <div key={k} title={`${a.name}: ${a.role}`}
                  className={cn("relative flex flex-col items-center gap-1 rounded-lg border px-1 py-1.5 text-[10.5px] font-medium transition-all",
                    st === "running" ? "bg-card shadow-md" : st === "done" ? "bg-card" : "bg-muted/40 text-muted-foreground opacity-60")}
                  style={st === "running" ? { borderColor: a.color, color: a.color } : undefined}>
                  {st === "running" ? <Loader2 className="size-3.5 animate-spin" /> : st === "done" ? <Check className="size-3.5 text-emerald-600" /> : <a.icon className="size-3.5" />}
                  <span className="truncate">{a.name}</span>
                </div>
              )
            })}
          </div>
        </div>
        <div className="flex items-center justify-between border-b px-4 py-2">
          <span className="flex items-center gap-2 text-[13px] font-semibold"><Sparkles className="size-3.5 text-violet-600" /> Agent activity</span>
          {state.agent && <span className="truncate text-[11px]" style={{ color: P_AGENTS[state.agent].color }}>{P_AGENTS[state.agent].name} · {P_AGENTS[state.agent].role}</span>}
        </div>
        <div ref={feed} className="scroll-thin min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3">
          {state.entries.map((e) => <Block key={e.id} e={e} respond={respond} />)}
          {state.status === "done" && (
            <div className="relative overflow-hidden rounded-xl border border-emerald-200 bg-gradient-to-b from-emerald-50 to-white p-4">
              <BorderBeam size={160} duration={8} colorFrom="#34d399" colorTo="#60a5fa" />
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-2 text-sm font-semibold text-emerald-800"><CheckCircle2 className="size-4" /> Done</span>
                <span className="text-xs text-muted-foreground">{state.orders.length} order(s) · {inr(total)}</span>
              </div>
              <div className="prose prose-sm prose-neutral mt-2 max-w-none text-[13px] prose-p:my-1 prose-ul:my-1">{md(state.summary)}</div>
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
