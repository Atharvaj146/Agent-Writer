import { Check, RotateCw } from "lucide-react";
import { motion } from "motion/react";
import { AGENTS, type AgentNode } from "../lib";
import AgentIcon from "./AgentIcon";

interface Props {
  done: Set<string>;
  active: string | null;
  revision?: number;
  maxRevisions?: number;
  failed?: boolean;
  compact?: boolean;
}

/** The agent team as a live constellation: done → glowing, active → orbiting ring. */
export default function Pipeline({ done, active, revision = 0, maxRevisions = 2, failed, compact }: Props) {
  const progress = AGENTS.filter((a) => done.has(a.node)).length / (AGENTS.length - 1);
  return (
    <div className="relative">
      <div className="absolute left-[8%] right-[8%] top-7 h-px bg-white/10" />
      <motion.div
        className="absolute left-[8%] top-7 h-px bg-gradient-to-r from-iris-400 via-iris-300 to-ember-300 shadow-[0_0_12px_rgba(165,151,255,.8)]"
        initial={false}
        animate={{ width: `${Math.min(progress, 1) * 84}%` }}
        transition={{ type: "spring", stiffness: 60, damping: 18 }}
      />
      <ol className="relative grid grid-cols-6 gap-1">
        {AGENTS.map((a) => {
          const isDone = done.has(a.node);
          const isActive = active === a.node;
          const isLoop = (a.node === "writer" || a.node === "critic") && revision > 0;
          return (
            <li key={a.node} className="flex flex-col items-center text-center">
              <div className="relative h-14 w-14">
                {isActive && !failed && (
                  <>
                    <span className="absolute -inset-2 rounded-full bg-iris-500/25 blur-md" />
                    <motion.span
                      className="absolute -inset-1 rounded-full"
                      style={{ background: "conic-gradient(from 0deg, transparent 0 55%, #a597ff 75%, #ffd19c 95%, transparent)" }}
                      animate={{ rotate: 360 }}
                      transition={{ duration: 1.6, repeat: Infinity, ease: "linear" }}
                    />
                  </>
                )}
                <div
                  className={[
                    "relative flex h-14 w-14 items-center justify-center rounded-full border transition-all duration-500",
                    isActive
                      ? failed ? "border-amber-400/60 bg-amber-500/15 text-amber-200" : "border-transparent bg-ink-800 text-white"
                      : isDone
                        ? "border-iris-400/50 bg-gradient-to-br from-iris-500/40 to-iris-600/20 text-white shadow-[0_0_24px_-4px_rgba(139,124,255,.7)]"
                        : "border-white/10 bg-ink-900/80 text-white/35",
                  ].join(" ")}
                >
                  <AgentIcon node={a.node as AgentNode} className="h-5 w-5" />
                  {isDone && !isActive && (
                    <motion.span
                      initial={{ scale: 0 }} animate={{ scale: 1 }}
                      className="absolute -right-0.5 -bottom-0.5 flex h-5 w-5 items-center justify-center rounded-full bg-emerald-400 text-ink-950"
                    >
                      <Check className="h-3 w-3" strokeWidth={3} />
                    </motion.span>
                  )}
                </div>
                {isLoop && a.node === "critic" && (
                  <motion.span
                    initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
                    className="absolute -top-6 left-1/2 flex -translate-x-1/2 items-center gap-1 whitespace-nowrap rounded-full border border-ember-400/30 bg-ember-400/10 px-2 py-0.5 text-[10px] font-medium text-ember-300"
                  >
                    <RotateCw className="h-2.5 w-2.5" /> revision {revision}/{maxRevisions}
                  </motion.span>
                )}
              </div>
              <span className={`mt-3 text-xs font-medium sm:text-sm ${isActive || isDone ? "text-white" : "text-white/40"}`}>
                {a.label}
              </span>
              {!compact && (
                <span className="mt-1 hidden max-w-[11rem] text-[11px] leading-snug text-white/40 md:block">
                  {a.role}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
