import {
  Check, Copy, Download, ExternalLink, LoaderCircle, PenLine, Plus, Repeat2, Workflow, X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { download, FORMAT_META, host, slug, TRACE_TO_NODE, AGENTS } from "../lib";
import type { Format, Piece, RunResult, TraceEntry } from "../types";
import ContentPreview, { type CiteTarget } from "./ContentPreview";
import EvidencePanel from "./EvidencePanel";
import PublishPanel from "./PublishPanel";
import Scorecard from "./Scorecard";

const LABEL = Object.fromEntries(AGENTS.map((a) => [a.node, a.label]));

interface Props {
  result: RunResult;
  extras: Partial<Record<Format, Piece>>;
  planTrace: TraceEntry[];
  isExample: boolean;
  repurposing: Format | null;
  onRepurpose: (f: Format) => void;
  onNew: () => void;
}

function TraceModal({ trace, onClose }: { trace: TraceEntry[]; onClose: () => void }) {
  const total = trace.reduce((a, t) => ({ calls: a.calls + t.calls, tokens: a.tokens + t.tokens, s: a.s + t.seconds }), { calls: 0, tokens: 0, s: 0 });
  return (
    <motion.div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-950/70 p-4 backdrop-blur-sm"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
      <motion.div role="dialog" aria-label="Agent trace" onClick={(e) => e.stopPropagation()}
        initial={{ y: 24, scale: 0.97 }} animate={{ y: 0, scale: 1 }} exit={{ y: 24, scale: 0.97 }}
        className="glass-strong w-full max-w-3xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-white/10 px-6 py-4">
          <div>
            <h3 className="font-display text-2xl text-white">Agent trace</h3>
            <p className="text-xs text-white/40">{total.calls} LLM calls · {total.tokens.toLocaleString()} tokens · {total.s.toFixed(1)}s</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-white/50 hover:bg-white/10"><X className="h-5 w-5" /></button>
        </div>
        <div className="max-h-[65vh] overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-ink-900 text-[11px] uppercase tracking-wider text-white/40">
              <tr>{["Agent", "What happened", "Model", "Calls", "Tokens", "Time"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {trace.map((t, i) => (
                <tr key={i} className="border-t border-white/5 align-top">
                  <td className="px-4 py-3 font-medium text-white">{LABEL[TRACE_TO_NODE[t.agent]] ?? t.agent}</td>
                  <td className="px-4 py-3 text-white/60">{t.note}</td>
                  <td className="px-4 py-3"><code className="text-xs text-white/50">{t.model}</code>{t.cached && <span className="ml-1 text-[10px] text-emerald-300/70">cached</span>}</td>
                  <td className="px-4 py-3 tabular-nums text-white/70">{t.calls}</td>
                  <td className="px-4 py-3 tabular-nums text-white/70">{t.tokens.toLocaleString()}</td>
                  <td className="px-4 py-3 tabular-nums text-white/70">{t.seconds.toFixed(1)}s</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </motion.div>
    </motion.div>
  );
}

export default function ResultView({ result, extras, planTrace, isExample, repurposing, onRepurpose, onNew }: Props) {
  const [tab, setTab] = useState<Format>(result.format);
  const [cite, setCite] = useState<CiteTarget | null>(null);
  const [copied, setCopied] = useState(false);
  const [showTrace, setShowTrace] = useState(false);

  // jump to a freshly repurposed format as soon as it arrives
  const known = useRef(Object.keys(extras).length);
  useEffect(() => {
    const keys = Object.keys(extras) as Format[];
    if (keys.length > known.current) setTab(keys[keys.length - 1]);
    known.current = keys.length;
  }, [extras]);

  const piece: Piece = tab === result.format ? result : extras[tab] ?? result;
  const repurposed = tab !== result.format;
  const formats = [result.format, ...(Object.keys(extras) as Format[]).filter((f) => f !== result.format)];
  const missing = (Object.keys(FORMAT_META) as Format[]).filter((f) => !formats.includes(f));
  const trace = [...planTrace, ...result.trace];
  const seconds = (repurposed ? piece.trace : trace).reduce((a, t) => a + t.seconds, 0);
  const feedback = repurposed ? null : result.feedback;
  const calls = repurposed ? piece.llm_calls : trace.reduce((a, t) => a + t.calls, 0);

  const copy = async () => {
    await navigator.clipboard.writeText(piece.markdown);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  return (
    <div className="mx-auto max-w-6xl px-5">
      <motion.header initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 text-xs text-white/45">
            <span>{FORMAT_META[result.format].label}</span><span>·</span><span>for {result.audience}</span>
            <span>·</span><span className="capitalize">{result.tone}</span>
            {isExample && <span className="rounded-full bg-white/10 px-2 py-0.5 text-white/60">example</span>}
          </div>
          <h2 className="mt-2 font-display text-4xl leading-tight text-white md:text-5xl">{result.outline?.title ?? result.topic}</h2>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => setShowTrace(true)} className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 px-3.5 py-2.5 text-sm text-white/70 hover:bg-white/5 hover:text-white">
            <Workflow className="h-4 w-4" /> Agent trace
          </button>
          <button onClick={onNew} className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2.5 text-sm font-medium text-ink-950 hover:bg-white/90">
            <PenLine className="h-4 w-4" /> New piece
          </button>
        </div>
      </motion.header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <div className="flex rounded-2xl border border-white/10 bg-white/[0.03] p-1">
              {formats.map((f) => (
                <button key={f} onClick={() => setTab(f)}
                  className={`relative rounded-xl px-4 py-2 text-sm transition ${tab === f ? "text-ink-950" : "text-white/60 hover:text-white"}`}>
                  {tab === f && <motion.span layoutId="tab" className="absolute inset-0 rounded-xl bg-white" transition={{ type: "spring", stiffness: 400, damping: 34 }} />}
                  <span className="relative">{FORMAT_META[f].short}</span>
                </button>
              ))}
            </div>
            {!isExample && missing.map((f) => (
              <button key={f} disabled={repurposing !== null} onClick={() => onRepurpose(f)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-dashed border-iris-400/40 px-3 py-2 text-sm text-iris-200 transition hover:bg-iris-500/10 disabled:opacity-50">
                {repurposing === f ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Repeat2 className="h-4 w-4" />}
                {repurposing === f ? `Repurposing…` : <>Repurpose as {FORMAT_META[f].short}</>}
              </button>
            ))}
            <div className="ml-auto flex gap-2">
              <button onClick={copy} className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 px-3 py-2 text-sm text-white/70 hover:bg-white/5 hover:text-white">
                {copied ? <Check className="h-4 w-4 text-emerald-300" /> : <Copy className="h-4 w-4" />} {copied ? "Copied" : "Copy"}
              </button>
              <button onClick={() => download(`${slug(result.topic)}-${tab}.md`, piece.markdown)} className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 px-3 py-2 text-sm text-white/70 hover:bg-white/5 hover:text-white">
                <Download className="h-4 w-4" /> .md
              </button>
            </div>
          </div>

          <AnimatePresence mode="wait">
            <motion.div key={tab} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.3 }} className="glass p-6 md:p-10">
              {repurposed && (
                <p className="mb-6 rounded-xl border border-iris-400/20 bg-iris-500/10 px-4 py-2.5 text-sm text-iris-100">
                  Repurposed by the repurpose agent from the same verified facts — citations point at the same sources.
                </p>
              )}
              <ContentPreview piece={piece} onOpen={setCite} />
              <p className="mt-8 border-t border-white/10 pt-4 text-xs text-white/35">
                Click any <span className="rounded border border-emerald-400/40 px-1 text-emerald-200">n</span> to see the source passage behind it.
                Green: supported · Amber: flagged · Violet: not checked.
              </p>
            </motion.div>
          </AnimatePresence>
        </section>

        <aside className="space-y-5">
          <Scorecard piece={piece} feedback={feedback} seconds={seconds} calls={calls} isExample={isExample} repurposed={repurposed} />
          <PublishPanel key={tab} piece={piece} title={result.outline?.title ?? result.topic} />

          <div className="glass p-5">
            <div className="label">Sources</div>
            <ol className="space-y-1">
              {piece.sources.map((s) => (
                <li key={s.n}>
                  <button onClick={() => setCite({ n: s.n })} className="group flex w-full items-start gap-3 rounded-xl p-2 text-left hover:bg-white/5">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-iris-500/20 text-xs font-semibold text-iris-200">{s.n}</span>
                    <span className="min-w-0">
                      <span className="line-clamp-2 text-sm text-white/85 group-hover:text-white">{s.title}</span>
                      <span className="text-xs text-white/35">{host(s.url)}</span>
                    </span>
                    <a href={s.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} aria-label={`Open ${host(s.url)}`}
                      className="ml-auto shrink-0 rounded-md p-1 text-white/30 hover:text-white"><ExternalLink className="h-3.5 w-3.5" /></a>
                  </button>
                </li>
              ))}
              {piece.sources.length === 0 && <li className="text-sm text-white/40">No sources were used.</li>}
            </ol>
          </div>

          {!repurposed && feedback && (feedback.issues.length > 0 || feedback.unsupported_claims.length > 0) && (
            <div className="glass p-5">
              <div className="label">Fact-checker notes</div>
              <ul className="space-y-2 text-sm">
                {feedback.unsupported_claims.map((c, i) => (
                  <li key={`u${i}`} className="rounded-xl border-l-2 border-amber-400/60 bg-amber-400/[0.06] px-3 py-2 text-amber-100/80">{c}</li>
                ))}
                {feedback.issues.slice(0, 4).map((c, i) => (
                  <li key={`i${i}`} className="rounded-xl border-l-2 border-white/20 bg-white/[0.03] px-3 py-2 text-white/60">{c}</li>
                ))}
              </ul>
            </div>
          )}
          {repurposed && piece.issues && piece.issues.length > 0 && (
            <div className="glass p-5">
              <div className="label">Automatic checks</div>
              <ul className="space-y-2 text-sm text-white/60">{piece.issues.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </div>
          )}
          {!isExample && missing.length === 0 && (
            <p className="flex items-center gap-1.5 px-1 text-xs text-white/35"><Plus className="h-3 w-3" /> All three formats ready.</p>
          )}
        </aside>
      </div>

      <EvidencePanel target={cite} evidence={piece.evidence} onClose={() => setCite(null)} />
      <AnimatePresence>{showTrace && <TraceModal trace={trace} onClose={() => setShowTrace(false)} />}</AnimatePresence>
    </div>
  );
}
