import { ArrowRight, AtSign, FileText, LoaderCircle, MessageSquareText } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { FORMAT_META, IDEAS, TONES } from "../lib";
import type { ExampleSummary, Format, Inputs } from "../types";

const FORMAT_ICON = { blog: FileText, linkedin: MessageSquareText, x_thread: AtSign } as const;

interface Props {
  initial: Inputs;
  busy: boolean;
  examples: ExampleSummary[];
  onSubmit: (inputs: Inputs) => void;
  onExample: (id: string) => void;
}

export default function Composer({ initial, busy, examples, onSubmit, onExample }: Props) {
  const [v, setV] = useState<Inputs>(initial);
  const valid = v.topic.trim().length >= 5;
  const set = <K extends keyof Inputs>(k: K, val: Inputs[K]) => setV((s) => ({ ...s, [k]: val }));

  return (
    <div className="mx-auto max-w-5xl px-5">
      <motion.section
        initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }}
        className="pt-10 pb-10 text-center md:pt-16"
      >
        <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs text-white/60">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_#34d399]" />
          Six agents · real sources · fact-checked before you read it
        </span>
        <h1 className="mt-6 font-display text-5xl leading-[1.02] tracking-tight text-white sm:text-6xl md:text-7xl">
          Writing you can <em className="text-gradient">cite</em>,<br className="hidden sm:block" /> by a team of agents.
        </h1>
        <p className="mx-auto mt-5 max-w-2xl text-base text-white/55 md:text-lg">
          A planner, researcher, writer, fact-checker and editor turn one topic into a blog post,
          LinkedIn post or X thread — every factual claim linked to the passage it came from.
        </p>
      </motion.section>

      <motion.form
        initial={{ opacity: 0, y: 32, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.8, delay: 0.12, ease: [0.22, 1, 0.36, 1] }}
        className="glass relative p-5 md:p-7"
        onSubmit={(e) => { e.preventDefault(); if (valid && !busy) onSubmit({ ...v, topic: v.topic.trim() }); }}
      >
        <div className="pointer-events-none absolute -inset-px rounded-3xl bg-gradient-to-b from-white/15 via-transparent to-transparent opacity-60 [mask:linear-gradient(#000,#000)_content-box,linear-gradient(#000,#000)] [mask-composite:exclude] p-px" />
        <label htmlFor="topic" className="label">What should we write about?</label>
        <textarea
          id="topic" rows={3} maxLength={300} value={v.topic}
          onChange={(e) => set("topic", e.target.value)}
          placeholder="e.g. How CRISPR gene editing works and where it is used today"
          className="field resize-none font-display text-2xl leading-snug md:text-3xl"
        />
        <div className="mt-3 flex flex-wrap gap-2">
          {IDEAS.map((idea) => (
            <button
              key={idea} type="button" onClick={() => set("topic", idea)}
              className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1.5 text-xs text-white/60 transition hover:border-iris-400/40 hover:bg-iris-500/10 hover:text-white"
            >
              {idea}
            </button>
          ))}
        </div>

        <div className="mt-6">
          <span className="label">Format</span>
          <div className="grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Format">
            {(Object.keys(FORMAT_META) as Format[]).map((f) => {
              const Icon = FORMAT_ICON[f];
              const on = v.format === f;
              return (
                <button
                  key={f} type="button" role="radio" aria-checked={on} onClick={() => set("format", f)}
                  className={`group relative overflow-hidden rounded-2xl border p-4 text-left transition ${
                    on ? "border-iris-400/60 bg-iris-500/[0.12] shadow-[0_0_30px_-10px_rgba(139,124,255,.8)]"
                      : "border-white/10 bg-white/[0.02] hover:border-white/20 hover:bg-white/[0.04]"}`}
                >
                  <Icon className={`h-5 w-5 ${on ? "text-iris-300" : "text-white/40"}`} strokeWidth={1.75} />
                  <div className="mt-3 font-medium text-white">{FORMAT_META[f].label}</div>
                  <div className="mt-0.5 text-xs text-white/45">{FORMAT_META[f].spec}</div>
                  {on && <motion.span layoutId="fmt-dot" className="absolute top-4 right-4 h-2 w-2 rounded-full bg-iris-300 shadow-[0_0_10px_#c4bcff]" />}
                </button>
              );
            })}
          </div>
        </div>

        <div className="mt-6 grid gap-5 md:grid-cols-[1.2fr_1fr]">
          <div>
            <label htmlFor="audience" className="label">Audience</label>
            <input id="audience" className="field" maxLength={120} value={v.audience}
              onChange={(e) => set("audience", e.target.value)} placeholder="curious non-experts" />
          </div>
          <div>
            <span className="label">Tone</span>
            <div className="flex flex-wrap gap-2">
              {TONES.map((t) => (
                <button key={t} type="button" onClick={() => set("tone", t)}
                  className={`rounded-xl px-3 py-2 text-sm capitalize transition ${v.tone === t
                    ? "bg-white text-ink-950" : "border border-white/10 text-white/60 hover:text-white"}`}>
                  {t}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-7 flex flex-col-reverse items-stretch justify-between gap-4 sm:flex-row sm:items-center">
          <p className="text-xs text-white/40">You'll review the plan before any research starts · ≤ 8 LLM calls per piece</p>
          <button
            type="submit" disabled={!valid || busy}
            className="group inline-flex items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-iris-500 to-iris-600 px-6 py-3.5 font-medium text-white shadow-[0_10px_40px_-10px_rgba(111,92,245,.9)] transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : null}
            {busy ? "Planning…" : "Plan my piece"}
            {!busy && <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" />}
          </button>
        </div>
      </motion.form>

      {examples.length > 0 && (
        <section className="mt-14">
          <div className="mb-4 flex items-end justify-between">
            <h2 className="font-display text-3xl text-white">See finished pieces</h2>
            <span className="text-xs text-white/40">Real runs, replayed · no quota used</span>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            {examples.map((ex, i) => {
              const Icon = FORMAT_ICON[ex.format];
              return (
                <motion.button
                  key={ex.id} onClick={() => onExample(ex.id)}
                  initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}
                  transition={{ delay: i * 0.08 }} whileHover={{ y: -4 }}
                  className="glass group p-5 text-left transition hover:border-iris-400/30"
                >
                  <div className="flex items-center justify-between text-xs text-white/45">
                    <span className="inline-flex items-center gap-1.5"><Icon className="h-3.5 w-3.5" />{FORMAT_META[ex.format].label}</span>
                    {ex.score != null && <span className="text-emerald-300/80">{ex.score}/10 checked</span>}
                  </div>
                  <p className="mt-3 font-display text-xl leading-snug text-white first-letter:uppercase">{ex.topic}</p>
                  <p className="mt-3 text-xs text-white/40">For {ex.audience} · {ex.sources} sources</p>
                  <span className="mt-4 inline-flex items-center gap-1 text-sm text-iris-300 opacity-70 transition group-hover:opacity-100">
                    Open <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </motion.button>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
