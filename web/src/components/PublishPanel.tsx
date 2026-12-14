import { Check, Copy, ExternalLink, KeyRound, LoaderCircle, Send } from "lucide-react";
import { useState, type ReactNode } from "react";
import { ApiError, getDevtoKey, publishDevto, setDevtoKey } from "../api";
import { linkedinIntent, linkedinText, threadPosts, xIntent, xSourcePosts } from "../lib";
import type { Piece } from "../types";

function useCopy() {
  const [done, setDone] = useState<string | null>(null);
  const copy = async (id: string, text: string) => {
    try { await navigator.clipboard.writeText(text); } catch { /* clipboard blocked: the link still opens */ }
    setDone(id);
    setTimeout(() => setDone((d) => (d === id ? null : d)), 1800);
  };
  return { done, copy };
}

const primary = "inline-flex w-full items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium transition disabled:opacity-50";
const secondary = "inline-flex w-full items-center justify-center gap-2 rounded-xl border border-white/10 px-4 py-2.5 text-sm text-white/75 transition hover:bg-white/5 hover:text-white";

function Note({ children }: { children: ReactNode }) {
  return <p className="text-xs leading-relaxed text-white/40">{children}</p>;
}

/** Copies the text, then opens the platform's composer pre-filled (in case it ignores the text). */
function ShareButton({ label, href, text, className }: { label: string; href: string; text: string; className: string }) {
  const { done, copy } = useCopy();
  return (
    <a href={href} target="_blank" rel="noreferrer" onClick={() => copy("share", text)} className={`${primary} ${className}`}>
      {done ? <Check className="h-4 w-4" /> : <ExternalLink className="h-4 w-4" />} {label}
    </a>
  );
}

function LinkedIn({ piece }: { piece: Piece }) {
  const { done, copy } = useCopy();
  const text = linkedinText(piece.final_text, piece.sources);
  return (
    <div className="space-y-2.5">
      <ShareButton label="Share on LinkedIn" href={linkedinIntent(text)} text={text} className="bg-[#0a66c2] text-white hover:brightness-110" />
      <button onClick={() => copy("all", text)} className={secondary}>
        {done ? <Check className="h-4 w-4 text-emerald-300" /> : <Copy className="h-4 w-4" />} Copy post with sources
      </button>
      <Note>Opens LinkedIn with the post filled in (it's also copied, in case the box is empty — just paste). You review it and click Post.</Note>
    </div>
  );
}

function XThread({ piece }: { piece: Piece }) {
  const { done, copy } = useCopy();
  const posts = threadPosts(piece.final_text);
  const sourcePosts = xSourcePosts(piece.sources);
  return (
    <div className="space-y-2.5">
      <ShareButton label="Start the thread on X" href={xIntent(posts[0] ?? "")} text={posts[0] ?? ""} className="bg-white text-ink-950 hover:bg-white/90" />
      <Note>Post the first one, then reply to it with each next post using the copy buttons on the cards, and finish with the sources:</Note>
      {sourcePosts.map((p, i) => (
        <button key={i} onClick={() => copy(`s${i}`, p)} className={secondary}>
          {done === `s${i}` ? <Check className="h-4 w-4 text-emerald-300" /> : <Copy className="h-4 w-4" />}
          Copy sources post{sourcePosts.length > 1 ? ` ${i + 1}/${sourcePosts.length}` : ""}
        </button>
      ))}
      <button onClick={() => copy("all", [...posts, ...sourcePosts].join("\n\n"))} className={secondary}>
        {done === "all" ? <Check className="h-4 w-4 text-emerald-300" /> : <Copy className="h-4 w-4" />} Copy whole thread
      </button>
    </div>
  );
}

function Blog({ piece, title }: { piece: Piece; title: string }) {
  const { done, copy } = useCopy();
  const [key, setKey] = useState(getDevtoKey());
  const [editing, setEditing] = useState(!getDevtoKey());
  const [state, setState] = useState<{ busy?: boolean; url?: string; error?: string }>({});

  const send = async () => {
    setState({ busy: true });
    try {
      const r = await publishDevto(title, piece.final_text, piece.sources);
      setState({ url: r.edit_url });
    } catch (e) {
      if (e instanceof ApiError && (e.code === "devto_auth" || e.code === "no_devto_key")) setEditing(true);
      setState({ error: e instanceof Error ? e.message : "Couldn't create the draft." });
    }
  };

  return (
    <div className="space-y-2.5">
      {editing ? (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); setDevtoKey(key); setEditing(!key.trim()); }}>
          <label htmlFor="devto" className="text-xs text-white/55">
            Your dev.to API key — create one at{" "}
            <a href="https://dev.to/settings/extensions" target="_blank" rel="noreferrer" className="text-iris-300 underline">dev.to → Settings → Extensions</a>
          </label>
          <div className="flex gap-2">
            <input id="devto" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
              placeholder="dev.to API key" className="field !rounded-xl !py-2 font-mono text-sm" />
            <button type="submit" disabled={key.trim().length < 16} className="rounded-xl bg-white px-3 text-sm font-medium text-ink-950 disabled:opacity-40">Save</button>
          </div>
        </form>
      ) : (
        <button onClick={send} disabled={state.busy} className={`${primary} bg-white text-ink-950 hover:bg-white/90`}>
          {state.busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          {state.busy ? "Creating draft…" : "Send to dev.to as a draft"}
        </button>
      )}
      {state.url && (
        <a href={state.url} target="_blank" rel="noreferrer" className="flex items-center gap-2 rounded-xl border border-emerald-400/30 bg-emerald-400/10 px-3 py-2 text-sm text-emerald-200">
          <Check className="h-4 w-4" /> Draft created — open it on dev.to <ExternalLink className="ml-auto h-3.5 w-3.5" />
        </a>
      )}
      {state.error && <p className="rounded-xl border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-sm text-amber-100">{state.error}</p>}
      <button onClick={() => copy("md", piece.markdown)} className={secondary}>
        {done === "md" ? <Check className="h-4 w-4 text-emerald-300" /> : <Copy className="h-4 w-4" />} Copy Markdown for other blogs
      </button>
      <Note>
        The draft stays private until you publish it on dev.to; citations become links to their sources.
        {!editing && (
          <> <button onClick={() => setEditing(true)} className="inline-flex items-center gap-1 text-white/55 underline hover:text-white"><KeyRound className="h-3 w-3" />change key</button></>
        )}
        {" "}Markdown pastes into Hashnode, Ghost or WordPress.
      </Note>
    </div>
  );
}

export default function PublishPanel({ piece, title }: { piece: Piece; title: string }) {
  return (
    <div className="glass p-5">
      <div className="label">Publish</div>
      {piece.format === "linkedin" && <LinkedIn piece={piece} />}
      {piece.format === "x_thread" && <XThread piece={piece} />}
      {piece.format === "blog" && <Blog piece={piece} title={title} />}
    </div>
  );
}
