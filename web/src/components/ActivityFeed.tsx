import { AnimatePresence, motion } from "motion/react";
import { AGENTS, TRACE_TO_NODE } from "../lib";
import type { TraceEntry } from "../types";
import AgentIcon from "./AgentIcon";

const LABEL = Object.fromEntries(AGENTS.map((a) => [a.node, a.label]));

export default function ActivityFeed({ entries, working }: { entries: TraceEntry[]; working?: string | null }) {
  return (
    <ol className="space-y-2.5" aria-live="polite">
      <AnimatePresence initial={false}>
        {entries.map((t, i) => {
          const node = TRACE_TO_NODE[t.agent] ?? "editor";
          return (
            <motion.li
              key={`${t.agent}-${i}`}
              layout
              initial={{ opacity: 0, y: 12, filter: "blur(6px)" }}
              animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
              transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
              className="flex items-start gap-3 rounded-2xl border border-white/[0.07] bg-white/[0.03] px-4 py-3"
            >
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-iris-500/15 text-iris-300">
                <AgentIcon node={node} className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium text-white">{LABEL[node] ?? t.agent}</span>
                  <span className="text-sm text-white/60">{t.note}</span>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-white/35">
                  {t.model !== "-" && <code className="rounded-md bg-white/5 px-1.5 py-0.5">{t.model}</code>}
                  <span>{t.seconds.toFixed(1)}s</span>
                  {t.tokens > 0 && <span>{t.tokens.toLocaleString()} tokens</span>}
                  {t.cached && <span className="text-emerald-300/70">cached</span>}
                </div>
              </div>
            </motion.li>
          );
        })}
        {working && (
          <motion.li
            key="working"
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="flex items-center gap-3 rounded-2xl border border-dashed border-iris-400/25 px-4 py-3"
          >
            <span className="relative flex h-2.5 w-2.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-iris-400 opacity-60" />
              <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-iris-400" />
            </span>
            <span className="shimmer-text text-sm font-medium">{LABEL[working] ?? working} is working…</span>
          </motion.li>
        )}
      </AnimatePresence>
    </ol>
  );
}
