import { motion } from "motion/react";
import type { Feedback, Piece } from "../types";

function Ring({ score }: { score: number | null }) {
  const r = 34;
  const c = 2 * Math.PI * r;
  const pct = score == null ? 0 : score / 10;
  return (
    <div className="relative h-24 w-24">
      <svg viewBox="0 0 80 80" className="h-24 w-24 -rotate-90">
        <circle cx="40" cy="40" r={r} className="fill-none stroke-white/10" strokeWidth="6" />
        <motion.circle
          cx="40" cy="40" r={r} fill="none" strokeWidth="6" strokeLinecap="round" stroke="url(#ring)"
          strokeDasharray={c} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - pct) }}
          transition={{ duration: 1.2, ease: [0.22, 1, 0.36, 1] }}
        />
        <defs>
          <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#a597ff" /><stop offset="1" stopColor="#ffd19c" />
          </linearGradient>
        </defs>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-display text-3xl text-white">{score ?? "–"}</span>
        <span className="text-[10px] text-white/40">/ 10</span>
      </div>
    </div>
  );
}

export default function Scorecard({ piece, feedback, seconds, calls, isExample, repurposed }: {
  piece: Piece; feedback: Feedback | null | undefined; seconds: number; calls: number;
  isExample: boolean; repurposed: boolean;
}) {
  const st = piece.evidence.stats;
  const verdict = repurposed
    ? { text: "Repurposed from verified facts", cls: "text-iris-200" }
    : feedback?.pass ? { text: "Fact-check passed", cls: "text-emerald-300" }
      : feedback?.unavailable ? { text: "Fact-check unavailable", cls: "text-white/60" }
        : st.flagged > 0
          ? { text: `${st.flagged} claim${st.flagged > 1 ? "s" : ""} still flagged`, cls: "text-amber-200" }
          : { text: "Claims supported · style notes", cls: "text-amber-200" };
  const stats: [string, string | number][] = [
    ["Sources", piece.sources.length],
    ["Cited claims", `${Math.round(st.coverage * 100)}%`],
    ["Supported", st.supported],
    ["Flagged", st.flagged],
    ["LLM calls", calls],
    ["Time", isExample ? "replay" : `${Math.round(seconds)}s`],
  ];
  return (
    <div className="glass p-5">
      <div className="flex items-center gap-4">
        <Ring score={repurposed ? null : feedback?.score ?? null} />
        <div>
          <div className="label !mb-1">Fact-checker</div>
          <div className={`font-medium ${verdict.cls}`}>{verdict.text}</div>
          <div className="mt-1 text-xs text-white/40">
            {st.cited_sentences} cited sentences · {st.factual_sentences} factual
          </div>
        </div>
      </div>
      <dl className="mt-5 grid grid-cols-3 gap-2">
        {stats.map(([k, v]) => (
          <div key={k} className="rounded-xl bg-white/[0.03] px-3 py-2.5">
            <dt className="text-[10px] uppercase tracking-wider text-white/35">{k}</dt>
            <dd className="mt-0.5 text-lg font-semibold tabular-nums text-white">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
