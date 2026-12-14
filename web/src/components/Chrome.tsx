import { GitBranch, KeyRound, Library, ShieldCheck, Trash, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { getDevtoKey, getOwnKey, setDevtoKey, setOwnKey, type Health } from "../api";
import { FORMAT_META, type LibraryItem } from "../lib";

export const REPO_URL = "https://github.com/Atharvaj146/Agent-Writer";

export function Nav({ health, onHome, onSettings, onLibrary, hasKey, libraryCount }: {
  health: Health | null; onHome: () => void; onSettings: () => void; onLibrary: () => void;
  hasKey: boolean; libraryCount: number;
}) {
  const online = health && Object.values(health.providers).some(Boolean);
  return (
    <header className="sticky top-0 z-30 border-b border-white/[0.06] bg-ink-950/60 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
        <button onClick={onHome} className="flex items-center gap-2.5" aria-label="AgentWriter home">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          <span className="font-display text-2xl text-white">AgentWriter</span>
        </button>
        <nav className="flex items-center gap-1 text-sm">
          <span className="mr-2 hidden items-center gap-1.5 text-xs text-white/40 sm:flex" title="API status">
            <span className={`h-1.5 w-1.5 rounded-full ${online || hasKey ? "bg-emerald-400" : health ? "bg-amber-400" : "bg-white/30"}`} />
            {online || hasKey ? "Agents online" : health ? "No server key" : "Connecting…"}
          </span>
          <button onClick={onLibrary} aria-label="Library" className="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-white/60 hover:bg-white/5 hover:text-white">
            <Library className="h-4 w-4" /><span className="hidden sm:inline">Library</span>
            {libraryCount > 0 && <span className="rounded-full bg-white/10 px-1.5 text-[10px]">{libraryCount}</span>}
          </button>
          <button onClick={onSettings} aria-label="Settings: use your own key" className="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-white/60 hover:bg-white/5 hover:text-white">
            <KeyRound className={`h-4 w-4 ${hasKey ? "text-emerald-300" : ""}`} /><span className="hidden sm:inline">Settings</span>
          </button>
          <a href={REPO_URL} target="_blank" rel="noreferrer" aria-label="Source code on GitHub"
            className="rounded-xl p-2 text-white/60 hover:bg-white/5 hover:text-white"><GitBranch className="h-4 w-4" /></a>
        </nav>
      </div>
    </header>
  );
}

function Overlay({ open, onClose, children, side }: { open: boolean; onClose: () => void; children: React.ReactNode; side?: boolean }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className={`fixed inset-0 z-50 flex bg-ink-950/70 backdrop-blur-sm ${side ? "justify-end" : "items-center justify-center p-4"}`}
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div onClick={(e) => e.stopPropagation()} role="dialog"
            initial={side ? { x: "100%" } : { y: 20, scale: 0.97 }} animate={side ? { x: 0 } : { y: 0, scale: 1 }}
            exit={side ? { x: "100%" } : { y: 20, scale: 0.97 }} transition={{ type: "spring", stiffness: 280, damping: 32 }}
            className={side ? "glass-strong h-full w-full max-w-md overflow-y-auto rounded-none rounded-l-3xl p-6" : "glass-strong w-full max-w-lg p-6"}>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function SettingsModal({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const [key, setKey] = useState(getOwnKey());
  const [devto, setDevto] = useState(getDevtoKey());
  const save = (k: string, d: string) => {
    setOwnKey(k); setKey(k); setDevtoKey(d); setDevto(d); onSaved(); onClose();
  };
  return (
    <Overlay open={open} onClose={onClose}>
      <div className="flex items-start justify-between">
        <h3 className="font-display text-3xl text-white">Your keys</h3>
        <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-white/50 hover:bg-white/10"><X className="h-5 w-5" /></button>
      </div>
      <p className="mt-2 text-sm leading-relaxed text-white/55">
        This demo shares a free model quota between all visitors. Paste a free{" "}
        <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer" className="text-iris-300 underline">Groq API key</a>{" "}
        to get your own daily quota and higher rate limits.
      </p>
      <label htmlFor="groq" className="label mt-5">Groq API key</label>
      <input id="groq" type="password" autoComplete="off" className="field font-mono text-sm" placeholder="gsk_…"
        value={key} onChange={(e) => setKey(e.target.value)} />
      <label htmlFor="devto-settings" className="label mt-5">dev.to API key <span className="normal-case tracking-normal text-white/30">(optional, for blog drafts)</span></label>
      <input id="devto-settings" type="password" autoComplete="off" className="field font-mono text-sm" placeholder="from dev.to → Settings → Extensions"
        value={devto} onChange={(e) => setDevto(e.target.value)} />
      <p className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-white/40">
        <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300/70" />
        Keys are stored only in this browser (localStorage) and sent only to this app's API with your own requests.
        The server never stores or logs it.
      </p>
      <div className="mt-6 flex justify-between gap-2">
        <button onClick={() => save("", "")} className="rounded-xl px-4 py-2.5 text-sm text-white/50 hover:bg-white/5 hover:text-white">Remove keys</button>
        <button onClick={() => save(key, devto)}
          disabled={(key.trim().length > 0 && key.trim().length < 20) || (devto.trim().length > 0 && devto.trim().length < 16)}
          className="rounded-xl bg-white px-5 py-2.5 text-sm font-medium text-ink-950 hover:bg-white/90 disabled:opacity-40">Save</button>
      </div>
    </Overlay>
  );
}

export function LibraryDrawer({ open, items, onClose, onOpen, onRemove }: {
  open: boolean; items: LibraryItem[]; onClose: () => void; onOpen: (i: LibraryItem) => void; onRemove: (id: string) => void;
}) {
  return (
    <Overlay open={open} onClose={onClose} side>
      <div className="flex items-center justify-between">
        <h3 className="font-display text-3xl text-white">Your library</h3>
        <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-white/50 hover:bg-white/10"><X className="h-5 w-5" /></button>
      </div>
      <p className="mt-1 text-xs text-white/40">Your last 8 pieces, saved in this browser only.</p>
      <ul className="mt-6 space-y-3">
        {items.map((it) => (
          <li key={it.id} className="group rounded-2xl border border-white/10 bg-white/[0.03] p-4 transition hover:border-iris-400/30">
            <button onClick={() => onOpen(it)} className="w-full text-left">
              <div className="text-xs text-white/40">{FORMAT_META[it.result.format].label} · {new Date(it.savedAt).toLocaleString()}</div>
              <div className="mt-1 font-display text-xl leading-snug text-white">{it.result.outline?.title ?? it.result.topic}</div>
            </button>
            <button onClick={() => onRemove(it.id)} className="mt-2 inline-flex items-center gap-1 text-xs text-white/35 hover:text-rose-300">
              <Trash className="h-3 w-3" /> Remove
            </button>
          </li>
        ))}
        {items.length === 0 && <li className="rounded-2xl border border-dashed border-white/10 p-6 text-center text-sm text-white/40">Finished pieces will appear here.</li>}
      </ul>
    </Overlay>
  );
}

export function Footer() {
  return (
    <footer className="mx-auto mt-24 max-w-6xl px-5 pb-10 text-xs text-white/35">
      <div className="flex flex-col justify-between gap-3 border-t border-white/[0.06] pt-6 sm:flex-row">
        <span>Built with LangGraph · FastAPI · React · free-tier models (Groq, OpenRouter) · DuckDuckGo & Wikipedia</span>
        <a href={REPO_URL} target="_blank" rel="noreferrer" className="hover:text-white">Source on GitHub</a>
      </div>
    </footer>
  );
}
