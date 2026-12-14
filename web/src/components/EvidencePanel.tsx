import { BadgeCheck, CircleExclamationPoint, CircleQuestionMark, ExternalLink, Quote, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect } from "react";
import { host } from "../lib";
import type { Evidence } from "../types";
import type { CiteTarget } from "./ContentPreview";

const VERDICT = {
  supported: { icon: BadgeCheck, text: "Supported by the source", cls: "text-emerald-300 bg-emerald-400/10 border-emerald-400/30" },
  flagged: { icon: CircleExclamationPoint, text: "Flagged by the fact-checker", cls: "text-amber-200 bg-amber-400/10 border-amber-400/30" },
  unchecked: { icon: CircleQuestionMark, text: "Not fact-checked (repurposed or checker unavailable)", cls: "text-white/70 bg-white/5 border-white/15" },
} as const;

export default function EvidencePanel({ target, evidence, onClose }: {
  target: CiteTarget | null; evidence: Evidence; onClose: () => void;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const cited = target ? (target.claim?.cites ?? [target.n]) : [];
  const sources = evidence.sources.filter((s) => cited.includes(s.n));
  const verdict = target?.claim ? VERDICT[target.claim.status] : null;

  return (
    <AnimatePresence>
      {target && (
        <>
          <motion.div className="fixed inset-0 z-40 bg-ink-950/60 backdrop-blur-sm" onClick={onClose}
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
          <motion.aside
            role="dialog" aria-label="Evidence for this claim"
            initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 260, damping: 32 }}
            className="glass-strong fixed top-0 right-0 bottom-0 z-50 w-full max-w-md overflow-y-auto rounded-none rounded-l-3xl p-6"
          >
            <div className="flex items-center justify-between">
              <span className="label !mb-0">Evidence</span>
              <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-white/50 hover:bg-white/10 hover:text-white"><X className="h-5 w-5" /></button>
            </div>

            {target.claim && (
              <blockquote className="mt-4 font-display text-2xl leading-snug text-white">“{target.claim.text.replace(/\s*\[\d+\]/g, "")}”</blockquote>
            )}
            {verdict && (
              <div className={`mt-4 inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-sm ${verdict.cls}`}>
                <verdict.icon className="h-4 w-4" /> {verdict.text}
              </div>
            )}

            <div className="mt-6 space-y-4">
              {sources.map((s) => (
                <div key={s.n} className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
                  <div className="flex items-start gap-3">
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-iris-500/20 text-sm font-semibold text-iris-200">{s.n}</span>
                    <div className="min-w-0">
                      <a href={s.url} target="_blank" rel="noreferrer" className="group inline-flex items-start gap-1 font-medium text-white hover:text-iris-200">
                        <span className="line-clamp-2">{s.title}</span>
                        <ExternalLink className="mt-1 h-3.5 w-3.5 shrink-0 opacity-50 group-hover:opacity-100" />
                      </a>
                      <div className="text-xs text-white/40">{host(s.url)}</div>
                    </div>
                  </div>
                  {s.facts.map((f) => (
                    <div key={f.id} className="mt-4">
                      <div className="text-sm font-medium text-white/85">{f.fact}</div>
                      <div className="mt-2 flex gap-2 rounded-xl bg-ink-950/60 p-3 text-[13px] leading-relaxed text-white/55">
                        <Quote className="h-3.5 w-3.5 shrink-0 text-iris-300/60" />
                        <span>{f.snippet}</span>
                      </div>
                    </div>
                  ))}
                  {s.facts.length === 0 && <p className="mt-3 text-xs text-white/40">Passage not stored for this example.</p>}
                </div>
              ))}
            </div>
            <p className="mt-6 text-xs leading-relaxed text-white/35">
              The researcher extracted each fact from the quoted passage; the fact-checker compared the
              sentence above against it.
            </p>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
