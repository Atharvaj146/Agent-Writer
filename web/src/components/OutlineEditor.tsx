import { ArrowLeft, ArrowRight, ChevronDown, ChevronUp, Plus, RefreshCw, Search, Trash, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import type { Outline } from "../types";

interface Props {
  outline: Outline;
  onApprove: (o: Outline, edited: boolean) => void;
  onReplan: () => void;
  onBack: () => void;
}

function ChipInput({ items, onChange, placeholder, max }: {
  items: string[]; onChange: (v: string[]) => void; placeholder: string; max?: number;
}) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const t = draft.trim();
    if (t && (!max || items.length < max)) onChange([...items, t]);
    setDraft("");
  };
  return (
    <div className="flex flex-wrap gap-2">
      {items.map((p, i) => (
        <span key={`${p}-${i}`} className="group inline-flex max-w-full items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] py-1.5 pr-1.5 pl-3 text-sm text-white/80">
          <span className="truncate">{p}</span>
          <button type="button" aria-label={`Remove ${p}`} onClick={() => onChange(items.filter((_, j) => j !== i))}
            className="rounded-md p-0.5 text-white/30 transition hover:bg-white/10 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </span>
      ))}
      {(!max || items.length < max) && (
        <input
          value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={placeholder}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} onBlur={add}
          className="min-w-[12rem] flex-1 rounded-xl border border-dashed border-white/15 bg-transparent px-3 py-1.5 text-sm outline-none placeholder:text-white/30 focus:border-iris-400/50"
        />
      )}
    </div>
  );
}

export default function OutlineEditor({ outline, onApprove, onReplan, onBack }: Props) {
  const [o, setO] = useState<Outline>(structuredClone(outline));
  const edited = JSON.stringify(o) !== JSON.stringify(outline);
  const sections = o.sections.filter((s) => s.heading.trim());
  const valid = sections.length >= 2 && o.search_queries.length >= 1 && o.title.trim().length > 0;

  const updateSection = (i: number, patch: Partial<Outline["sections"][number]>) =>
    setO((s) => ({ ...s, sections: s.sections.map((x, j) => (j === i ? { ...x, ...patch } : x)) }));
  const move = (i: number, d: -1 | 1) => setO((s) => {
    const arr = [...s.sections];
    [arr[i], arr[i + d]] = [arr[i + d], arr[i]];
    return { ...s, sections: arr };
  });

  return (
    <div className="mx-auto max-w-4xl px-5">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-2 rounded-full border border-ember-400/30 bg-ember-400/10 px-3 py-1 text-xs font-medium text-ember-300">
            ✋ Your turn · the agents are paused
          </span>
          <h2 className="mt-3 font-display text-4xl text-white md:text-5xl">Shape the plan</h2>
          <p className="mt-2 max-w-xl text-sm text-white/50">
            Edit anything. The researcher will run your search queries and the writer will follow your sections.
          </p>
        </div>
        {edited && <span className="rounded-full bg-iris-500/15 px-3 py-1 text-xs text-iris-300">edited</span>}
      </div>

      <div className="glass space-y-6 p-5 md:p-7">
        <div>
          <label htmlFor="title" className="label">Title</label>
          <input id="title" className="field font-display text-2xl md:text-3xl" value={o.title}
            onChange={(e) => setO({ ...o, title: e.target.value })} />
        </div>
        <div>
          <label htmlFor="hook" className="label">Hook</label>
          <input id="hook" className="field" value={o.hook} onChange={(e) => setO({ ...o, hook: e.target.value })} />
        </div>

        <div>
          <span className="label">Sections</span>
          <ol className="space-y-3">
            <AnimatePresence initial={false}>
              {o.sections.map((s, i) => (
                <motion.li key={i} layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }} className="rounded-2xl border border-white/10 bg-ink-900/60 p-4">
                  <div className="flex items-center gap-3">
                    <span className="font-display text-2xl text-white/25">{String(i + 1).padStart(2, "0")}</span>
                    <input value={s.heading} onChange={(e) => updateSection(i, { heading: e.target.value })}
                      aria-label={`Section ${i + 1} heading`}
                      className="min-w-0 flex-1 bg-transparent text-lg font-medium text-white outline-none placeholder:text-white/30"
                      placeholder="Section heading" />
                    <div className="flex items-center gap-0.5 text-white/35">
                      <button type="button" aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)} className="rounded-lg p-1.5 hover:bg-white/10 hover:text-white disabled:opacity-20"><ChevronUp className="h-4 w-4" /></button>
                      <button type="button" aria-label="Move down" disabled={i === o.sections.length - 1} onClick={() => move(i, 1)} className="rounded-lg p-1.5 hover:bg-white/10 hover:text-white disabled:opacity-20"><ChevronDown className="h-4 w-4" /></button>
                      <button type="button" aria-label="Delete section" onClick={() => setO({ ...o, sections: o.sections.filter((_, j) => j !== i) })} className="rounded-lg p-1.5 hover:bg-rose-500/15 hover:text-rose-300"><Trash className="h-4 w-4" /></button>
                    </div>
                  </div>
                  <div className="mt-3 pl-11">
                    <ChipInput items={s.key_points} onChange={(kp) => updateSection(i, { key_points: kp })} placeholder="Add a key point ↵" />
                  </div>
                </motion.li>
              ))}
            </AnimatePresence>
          </ol>
          {o.sections.length < 6 && (
            <button type="button" onClick={() => setO({ ...o, sections: [...o.sections, { heading: "", key_points: [] }] })}
              className="mt-3 inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm text-iris-300 hover:bg-iris-500/10">
              <Plus className="h-4 w-4" /> Add section
            </button>
          )}
        </div>

        <div>
          <span className="label inline-flex items-center gap-1.5"><Search className="h-3 w-3" /> Search queries (max 5)</span>
          <ChipInput items={o.search_queries} max={5} onChange={(q) => setO({ ...o, search_queries: q })} placeholder="Add a query ↵" />
        </div>
      </div>

      <div className="mt-6 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex gap-2">
          <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm text-white/60 hover:bg-white/5 hover:text-white">
            <ArrowLeft className="h-4 w-4" /> Back
          </button>
          <button type="button" onClick={onReplan} className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm text-white/60 hover:bg-white/5 hover:text-white">
            <RefreshCw className="h-4 w-4" /> New plan
          </button>
        </div>
        <button
          type="button" disabled={!valid}
          onClick={() => onApprove({ ...o, sections: sections.map((s) => ({ heading: s.heading.trim(), key_points: s.key_points })) }, edited)}
          className="group inline-flex items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-iris-500 to-iris-600 px-6 py-3.5 font-medium text-white shadow-[0_10px_40px_-10px_rgba(111,92,245,.9)] transition hover:brightness-110 disabled:opacity-40"
        >
          Approve & start research <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" />
        </button>
      </div>
      {!valid && <p className="mt-2 text-right text-xs text-amber-300/80">A plan needs a title, at least 2 sections and 1 search query.</p>}
    </div>
  );
}
