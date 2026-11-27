import { useCallback, useEffect, useRef, useState } from "react"

export type PAgent = "interpreter" | "sourcing" | "buyer" | "checker" | "reporter"
export const P_ORDER: PAgent[] = ["interpreter", "sourcing", "buyer", "checker", "reporter"]

export interface Offer {
  supplier: string
  supplier_name: string
  found: boolean
  sku?: string
  name?: string
  unit_price?: number
  total?: number
  qty?: number
  stock?: number
  delivery_days?: number
  arrives?: string
  meets_deadline?: boolean
  within_budget?: boolean
  rating?: number
}
export interface Triage { priority: string; priority_probs: Record<string, number>; urgent: number; ms: number }
export interface Item { part: string; quantity: number; need_by?: string | null; max_unit_price?: number | null; priority?: string; triage?: Triage }
export interface Order extends Offer { id: string; po: string }

export type Entry =
  | { id: number; agent: PAgent; kind: "header"; title: string }
  | { id: number; agent: PAgent; kind: "gen"; text: string; open: boolean }
  | { id: number; agent: PAgent; kind: "items"; items: Item[] }
  | { id: number; agent: PAgent; kind: "status"; text: string }
  | { id: number; agent: PAgent; kind: "offers"; item: Item; offers: Offer[]; choice?: string }
  | { id: number; agent: PAgent; kind: "decision"; choice: Offer; reason: string; probs?: Record<string, number> | null; names?: Record<string, string> }
  | { id: number; agent: PAgent; kind: "order"; order: Order }
  | { id: number; agent: PAgent; kind: "verify"; order: Order; ok: boolean; checks: string[] }
  | { id: number; agent: PAgent; kind: "note"; text: string }
  | { id: number; agent: PAgent; kind: "ask"; qid: string; askKind: string; text: string; options: string[]; answer?: string }
  | { id: number; agent: PAgent; kind: "error"; text: string }

export interface PState {
  status: "idle" | "running" | "done" | "error"
  agent: PAgent | null
  agentStatus: Record<PAgent, "waiting" | "running" | "done">
  title: string
  entries: Entry[]
  frame: string | null
  tab: string | null
  urls: Record<string, string>
  tabs: string[]
  action: string
  orders: Order[]
  summary: string
}

const fresh = (): PState => ({
  status: "idle",
  agent: null,
  agentStatus: Object.fromEntries(P_ORDER.map((k) => [k, "waiting"])) as PState["agentStatus"],
  title: "",
  entries: [],
  frame: null,
  tab: null,
  urls: {},
  tabs: [],
  action: "",
  orders: [],
  summary: "",
})

let eid = 0

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function apply(s: PState, ev: any): PState {
  const agent = (ev.agent ?? s.agent ?? "interpreter") as PAgent
  const push = (e: { kind: Entry["kind"] } & Record<string, unknown>) =>
    ({ ...s, entries: [...s.entries, { id: ++eid, agent, ...e } as unknown as Entry] })
  const closeGen = (entries: Entry[]) =>
    entries.map((e, i) => (i === entries.length - 1 && e.kind === "gen" && e.open ? { ...e, open: false } : e))

  switch (ev.type) {
    case "frame":
      return { ...s, frame: ev.data, tab: ev.tab }
    case "tab":
      return { ...s, tab: ev.tab, tabs: s.tabs.includes(ev.tab) ? s.tabs : [...s.tabs, ev.tab] }
    case "browser":
      return { ...s, urls: { ...s.urls, [ev.tab]: ev.url } }
    case "action":
      return { ...s, action: ev.text }
    case "agent_start": {
      const agentStatus = { ...s.agentStatus }
      P_ORDER.forEach((k) => agentStatus[k] === "running" && (agentStatus[k] = "done"))
      agentStatus[agent] = "running"
      return {
        ...s,
        agent,
        agentStatus,
        title: ev.title || s.title,
        entries: [...closeGen(s.entries), { id: ++eid, agent, kind: "header", title: ev.title ?? "" }],
      }
    }
    case "agent_done":
      return { ...s, agentStatus: { ...s.agentStatus, [agent]: "done" }, entries: closeGen(s.entries) }
    case "llm_start":
      return { ...s, entries: closeGen(s.entries) }
    case "token": {
      const last = s.entries[s.entries.length - 1]
      if (last && last.kind === "gen" && last.open)
        return { ...s, entries: [...s.entries.slice(0, -1), { ...last, text: last.text + ev.text }] }
      return push({ kind: "gen", text: ev.text, open: true })
    }
    case "items":
      return { ...s, entries: [...closeGen(s.entries), { id: ++eid, agent, kind: "items", items: ev.items }] }
    case "status":
      return push({ kind: "status", text: ev.text })
    case "offers":
      return { ...s, entries: [...closeGen(s.entries), { id: ++eid, agent, kind: "offers", item: ev.item, offers: ev.offers }] }
    case "decision": {
      const entries = closeGen(s.entries).map((e) =>
        e.kind === "offers" && e.item.part === ev.item.part && !e.choice ? { ...e, choice: ev.choice.supplier } : e,
      )
      const offers = entries.find((e) => e.kind === "offers" && e.item.part === ev.item.part)
      const names = offers && offers.kind === "offers" ? Object.fromEntries(offers.offers.map((o) => [o.supplier, o.supplier_name])) : {}
      return { ...s, entries: [...entries, { id: ++eid, agent, kind: "decision", choice: ev.choice, reason: ev.reason, probs: ev.probs, names }] }
    }
    case "order":
      return { ...push({ kind: "order", order: ev.order }), orders: [...s.orders, ev.order] }
    case "verify":
      return push({ kind: "verify", order: ev.order, ok: ev.ok, checks: ev.checks })
    case "note":
      return push({ kind: "note", text: ev.text })
    case "ask":
      return { ...s, entries: [...closeGen(s.entries), { id: ++eid, agent, kind: "ask", qid: ev.id, askKind: ev.kind, text: ev.text, options: ev.options ?? [] }] }
    case "answered":
      return { ...s, entries: s.entries.map((e) => (e.kind === "ask" && e.qid === ev.id ? { ...e, answer: ev.answer } : e)) }
    case "final":
      return {
        ...s,
        status: "done",
        agent: null,
        summary: ev.summary,
        action: "Task complete",
        agentStatus: Object.fromEntries(P_ORDER.map((k) => [k, "done"])) as PState["agentStatus"],
        entries: closeGen(s.entries),
      }
    case "error":
      return { ...push({ kind: "error", text: ev.message }), status: "error" }
    default:
      return s
  }
}

export function useProcure() {
  const [state, setState] = useState<PState>(fresh)
  const es = useRef<EventSource | null>(null)
  const started = useRef(0)
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    if (state.status !== "running") return
    const t = setInterval(() => setElapsed((Date.now() - started.current) / 1000), 100)
    return () => clearInterval(t)
  }, [state.status])

  const close = () => {
    es.current?.close()
    es.current = null
  }

  const run = useCallback((request: string) => {
    close()
    setState({ ...fresh(), status: "running" })
    started.current = Date.now()
    setElapsed(0)
    const replay = new URLSearchParams(location.search).has("replay") ? "&replay=1" : ""
    const src = new EventSource(`/api/procure/run?request=${encodeURIComponent(request)}${replay}`)
    es.current = src
    src.onmessage = (m) => {
      const ev = JSON.parse(m.data)
      if (ev.type === "run_end") {
        close()
        setState((s) => (s.status === "running" ? { ...s, status: "error", entries: [...s.entries, { id: ++eid, agent: s.agent ?? "reporter", kind: "error", text: "The run ended unexpectedly." }] } : s))
        return
      }
      setState((s) => apply(s, ev))
    }
    src.onerror = () => {
      close()
      setState((s) => (s.status === "running" ? { ...s, status: "error" } : s))
    }
  }, [])

  const respond = useCallback(async (qid: string, answer: string) => {
    if (new URLSearchParams(location.search).has("replay")) return
    await fetch("/api/procure/answer", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: qid, answer }) })
  }, [])

  const reset = useCallback(() => {
    close()
    setState(fresh())
  }, [])

  return { state, elapsed, run, respond, reset }
}
