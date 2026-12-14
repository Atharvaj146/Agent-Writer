import { CircleExclamationPoint, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api";
import ActivityFeed from "./components/ActivityFeed";
import { Footer, LibraryDrawer, Nav, SettingsModal } from "./components/Chrome";
import Composer from "./components/Composer";
import OutlineEditor from "./components/OutlineEditor";
import Pipeline from "./components/Pipeline";
import { loadLibrary, removeFromLibrary, saveToLibrary, TRACE_TO_NODE, type LibraryItem } from "./lib";
import type { ExampleSummary, Format, Inputs, Outline, Piece, RunResult, TraceEntry } from "./types";

// The result screen pulls in the markdown renderer; load it only when needed.
const ResultView = lazy(() => import("./components/ResultView"));

type Phase = "compose" | "planning" | "review" | "running" | "result";

const DEFAULT_INPUTS: Inputs = { topic: "", audience: "curious non-experts", format: "blog", tone: "informative" };

function useElapsed(running: boolean) {
  const [s, setS] = useState(0);
  useEffect(() => {
    if (!running) return;
    const t0 = Date.now();
    setS(0);
    const id = setInterval(() => setS((Date.now() - t0) / 1000), 250);
    return () => clearInterval(id);
  }, [running]);
  return s;
}

export default function App() {
  const [phase, setPhase] = useState<Phase>("compose");
  const [inputs, setInputs] = useState<Inputs>(DEFAULT_INPUTS);
  const [outline, setOutline] = useState<Outline | null>(null);
  const [planTrace, setPlanTrace] = useState<TraceEntry[]>([]);
  const [feed, setFeed] = useState<TraceEntry[]>([]);
  const [done, setDone] = useState<Set<string>>(new Set());
  const [active, setActive] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [calls, setCalls] = useState(0);
  const [result, setResult] = useState<RunResult | null>(null);
  const [extras, setExtras] = useState<Partial<Record<Format, Piece>>>({});
  const [repurposing, setRepurposing] = useState<Format | null>(null);
  const [isExample, setIsExample] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [health, setHealth] = useState<api.Health | null>(null);
  const [examples, setExamples] = useState<ExampleSummary[]>([]);
  const [library, setLibrary] = useState<LibraryItem[]>(loadLibrary);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [hasKey, setHasKey] = useState(Boolean(api.getOwnKey()));
  const abort = useRef<AbortController | null>(null);
  const elapsed = useElapsed(phase === "running");

  useEffect(() => {
    api.getHealth().then(setHealth).catch(() => setHealth(null));
    api.listExamples().then(setExamples).catch(() => setExamples([]));
  }, []);

  useEffect(() => { window.scrollTo({ top: 0, behavior: "smooth" }); }, [phase]);

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : "Something went wrong.");

  const reset = useCallback(() => {
    abort.current?.abort();
    setPhase("compose"); setOutline(null); setResult(null); setExtras({}); setFeed([]);
    setDone(new Set()); setActive(null); setRevision(0); setCalls(0); setIsExample(false);
  }, []);

  const startPlan = async (inp: Inputs) => {
    setInputs(inp); setError(null); setPhase("planning");
    setDone(new Set()); setActive("planner"); setFeed([]);
    try {
      const r = await api.plan(inp);
      setOutline(r.outline); setPlanTrace(r.trace); setCalls(r.llm_calls); setFeed(r.trace);
      setDone(new Set(["planner"])); setActive("approve_outline"); setPhase("review");
    } catch (e) { fail(e); setPhase("compose"); setActive(null); }
  };

  const startWrite = async (o: Outline, edited: boolean) => {
    setError(null); setPhase("running"); setRevision(0);
    setActive("researcher");
    const ctl = new AbortController();
    abort.current = ctl;
    try {
      await api.write(inputs, o, edited, {
        onActive: (node) => setActive(node),
        onStep: (d) => {
          setFeed((f) => [...f, ...d.trace]);
          setDone((s) => new Set([...s, d.node, ...d.trace.map((t) => TRACE_TO_NODE[t.agent])]));
          setActive((a) => (a === d.node ? null : a));
          setRevision(d.revision);
          setCalls(planTrace.reduce((a, t) => a + t.calls, 0) + d.llm_calls);
        },
        onResult: (r) => {
          setResult(r); setExtras({}); setIsExample(false); setPhase("result");
          setLibrary(saveToLibrary(r));
        },
      }, ctl.signal);
    } catch (e) {
      if (ctl.signal.aborted) return;
      fail(e); setPhase("review");
    }
  };

  const openExample = async (id: string) => {
    setError(null);
    try {
      const r = await api.getExample(id);
      setResult(r); setExtras({}); setPlanTrace([]); setIsExample(true); setPhase("result");
    } catch (e) { fail(e); }
  };

  const doRepurpose = async (target: Format) => {
    if (!result) return;
    setRepurposing(target); setError(null);
    try {
      const p = await api.repurpose(result, target);
      setExtras((x) => ({ ...x, [target]: p }));
    } catch (e) { fail(e); } finally { setRepurposing(null); }
  };

  const budget = health?.limits.llm_calls_per_run ?? 8;

  return (
    <div className="min-h-screen">
      <Nav health={health} hasKey={hasKey} libraryCount={library.length} onHome={reset}
        onSettings={() => setSettingsOpen(true)} onLibrary={() => setLibraryOpen(true)} />

      <AnimatePresence>
        {error && (
          <motion.div initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }}
            className="fixed top-20 left-1/2 z-40 w-[min(92vw,640px)] -translate-x-1/2" role="alert">
            <div className="glass-strong flex items-start gap-3 border-amber-400/30 p-4">
              <CircleExclamationPoint className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
              <p className="flex-1 text-sm text-white/80">{error}</p>
              <button onClick={() => setError(null)} aria-label="Dismiss" className="rounded-lg p-1 text-white/40 hover:text-white"><X className="h-4 w-4" /></button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <main className="pt-8">
        <AnimatePresence mode="wait">
          {(phase === "compose" || phase === "planning") && (
            <motion.div key="compose" exit={{ opacity: 0, y: -16 }} transition={{ duration: 0.3 }}>
              <Composer initial={inputs} busy={phase === "planning"} examples={examples}
                onSubmit={startPlan} onExample={openExample} />
              {phase === "planning" && (
                <div className="mx-auto mt-8 max-w-5xl px-5">
                  <Pipeline done={done} active={active} compact />
                </div>
              )}
              <HowItWorks />
            </motion.div>
          )}

          {phase === "review" && outline && (
            <motion.div key="review" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -16 }}>
              <div className="mx-auto mb-10 max-w-5xl px-5"><Pipeline done={done} active="approve_outline" /></div>
              <OutlineEditor outline={outline} onApprove={startWrite} onReplan={() => startPlan(inputs)} onBack={reset} />
            </motion.div>
          )}

          {phase === "running" && (
            <motion.div key="running" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mx-auto max-w-5xl px-5">
              <div className="text-center">
                <span className="label">The agents are writing</span>
                <h2 className="mx-auto max-w-3xl font-display text-4xl leading-tight text-white md:text-5xl">{outline?.title}</h2>
                <div className="mt-4 flex justify-center gap-6 text-sm text-white/50 tabular-nums">
                  <span>{elapsed.toFixed(0)}s elapsed</span>
                  <span>LLM calls {calls} / {budget}</span>
                </div>
              </div>
              <div className="glass mt-10 px-4 pt-10 pb-8 md:px-8"><Pipeline done={done} active={active} revision={revision} /></div>
              <div className="mx-auto mt-8 max-w-2xl"><ActivityFeed entries={feed} working={active} /></div>
              <p className="mt-6 text-center text-xs text-white/35">Usually 30–90 seconds. Free models sometimes need a short breather between calls.</p>
            </motion.div>
          )}

          {phase === "result" && result && (
            <motion.div key="result" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <Suspense fallback={<div className="py-32 text-center text-white/40">Loading…</div>}>
                <ResultView result={result} extras={extras} planTrace={planTrace} isExample={isExample}
                  repurposing={repurposing} onRepurpose={doRepurpose} onNew={reset} />
              </Suspense>
            </motion.div>
          )}
        </AnimatePresence>
      </main>
      <Footer />

      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} onSaved={() => setHasKey(Boolean(api.getOwnKey()))} />
      <LibraryDrawer open={libraryOpen} items={library} onClose={() => setLibraryOpen(false)}
        onRemove={(id) => setLibrary(removeFromLibrary(id))}
        onOpen={(it) => {
          setLibraryOpen(false); setResult(it.result); setExtras({}); setPlanTrace([]);
          setIsExample(false); setPhase("result");
        }} />
    </div>
  );
}

function HowItWorks() {
  const steps = [
    ["Plan", "A planner outlines the piece and drafts search queries. You approve or edit the plan."],
    ["Research", "DuckDuckGo + Wikipedia; pages are read, the best passages kept, and facts extracted with their URL."],
    ["Write ⇄ check", "The writer cites every claim; a fact-checker on a different model verifies each one against its passage — up to two revisions."],
    ["Polish", "An editor formats for the platform, enforces length limits and builds the numbered source list."],
  ];
  return (
    <section className="mx-auto mt-24 max-w-5xl px-5">
      <h2 className="font-display text-4xl text-white">How it works</h2>
      <div className="mt-8 grid gap-4 md:grid-cols-4">
        {steps.map(([t, d], i) => (
          <motion.div key={t} initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}
            transition={{ delay: i * 0.08 }} className="glass p-5">
            <div className="font-display text-3xl text-iris-300/70">{String(i + 1).padStart(2, "0")}</div>
            <div className="mt-3 font-medium text-white">{t}</div>
            <p className="mt-2 text-sm leading-relaxed text-white/50">{d}</p>
          </motion.div>
        ))}
      </div>
    </section>
  );
}
