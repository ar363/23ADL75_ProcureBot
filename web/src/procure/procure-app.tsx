import { useCallback, useEffect, useState } from "react"
import { Cpu, Sparkles } from "lucide-react"
import { cn } from "@/lib/utils"
import { Home, type Supplier } from "./home"
import { RunView } from "./run-view"
import { useProcure } from "./use-procure"

const STATUS = {
  idle: { label: "Ready", dot: "bg-neutral-400" },
  running: { label: "Working", dot: "bg-violet-500 animate-pulse" },
  done: { label: "Done", dot: "bg-emerald-500" },
  error: { label: "Error", dot: "bg-red-500" },
}

export default function ProcureApp() {
  const { state, elapsed, run, respond, reset } = useProcure()
  const [suppliers, setSuppliers] = useState<Supplier[]>([])
  const [limit, setLimit] = useState(50000)
  const [model, setModel] = useState("")
  const [request, setRequest] = useState("")

  const load = useCallback(() => {
    fetch("/api/procure/suppliers").then((r) => r.json()).then((d) => {
      setSuppliers(d.suppliers)
      setLimit(d.approval_limit)
      setModel(d.model)
    })
  }, [])
  useEffect(load, [load])

  const st = STATUS[state.status]
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 h-[57px] border-b bg-background/80 backdrop-blur">
        <div className="flex h-full items-center justify-between px-5">
          <button className="flex items-center gap-2.5" onClick={() => state.status !== "running" && (reset(), load())}>
            <span className="flex size-8 items-center justify-center rounded-lg bg-foreground text-background"><Sparkles className="size-4" /></span>
            <span className="text-[15px] font-semibold tracking-tight">ProcureBot</span>
            <span className="hidden rounded-md border px-1.5 py-0.5 text-[10.5px] font-medium text-muted-foreground sm:inline">Agentic procurement</span>
          </button>
          <div className="flex items-center gap-2">
            {model && (
              <span className="hidden items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[11px] text-muted-foreground md:flex">
                <Cpu className="size-3" /> {model}
              </span>
            )}
            <span className="flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium">
              <span className={cn("size-1.5 rounded-full", st.dot)} /> {st.label}
            </span>
          </div>
        </div>
      </header>
      {state.status === "idle" ? (
        <Home suppliers={suppliers} limit={limit} onRun={(r) => { setRequest(r); run(r) }} />
      ) : (
        <RunView state={state} elapsed={elapsed} request={request} suppliers={suppliers} respond={respond}
          onNew={() => { reset(); load() }} />
      )}
    </div>
  )
}
