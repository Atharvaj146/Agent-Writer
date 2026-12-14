import { Check, Copy } from "lucide-react";
import { useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import { citationClaims, linkCitations, tokenize, xLength } from "../lib";
import type { Claim, Piece } from "../types";

export interface CiteTarget { n: number; claim?: Claim }

const CHIP_TONE = {
  supported: "border-emerald-400/40 bg-emerald-400/10 text-emerald-200 hover:bg-emerald-400/20",
  flagged: "border-amber-400/50 bg-amber-400/15 text-amber-200 hover:bg-amber-400/25",
  unchecked: "border-iris-400/40 bg-iris-500/15 text-iris-200 hover:bg-iris-500/25",
} as const;

function Chip({ n, claim, onOpen }: { n: number; claim?: Claim; onOpen: (t: CiteTarget) => void }) {
  const tone = CHIP_TONE[claim?.status ?? "unchecked"];
  return (
    <button
      type="button" onClick={() => onOpen({ n, claim })}
      aria-label={`Source ${n}${claim ? `, ${claim.status}` : ""}`}
      className={`mx-0.5 inline-flex h-[1.35em] min-w-[1.35em] -translate-y-[0.1em] items-center justify-center rounded-md border px-1 align-middle font-sans text-[0.7em] font-semibold tabular-nums transition ${tone}`}
    >
      {n}
    </button>
  );
}

function RichText({ text, start, claims, onOpen }: {
  text: string; start: number; claims: (Claim | undefined)[]; onOpen: (t: CiteTarget) => void;
}) {
  const { tokens } = tokenize(text, start);
  return (
    <>
      {tokens.map((tk, k) =>
        tk.t === "text" ? <span key={k}>{tk.v}</span>
          : <Chip key={k} n={tk.n} claim={claims[tk.i]} onOpen={onOpen} />)}
    </>
  );
}

function CopyPost({ text, n }: { text: string; n: number }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" aria-label={`Copy post ${n}`} title="Copy this post"
      onClick={async () => { await navigator.clipboard.writeText(text).catch(() => {}); setDone(true); setTimeout(() => setDone(false), 1500); }}
      className="rounded-md p-1 text-white/35 transition hover:bg-white/10 hover:text-white">
      {done ? <Check className="h-3.5 w-3.5 text-emerald-300" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}

function Avatar() {
  return <span className="h-10 w-10 shrink-0 rounded-full bg-gradient-to-br from-iris-400 to-ember-400 ring-2 ring-white/10" />;
}

function Counter({ n, max }: { n: number; max: number }) {
  return <span className={`text-xs tabular-nums ${n > max ? "font-semibold text-rose-300" : "text-white/35"}`}>{n.toLocaleString()} / {max.toLocaleString()}</span>;
}

export default function ContentPreview({ piece, onOpen }: { piece: Piece; onOpen: (t: CiteTarget) => void }) {
  const claims = citationClaims(piece.final_text, piece.evidence.claims);

  if (piece.format === "blog") {
    let occurrence = 0;
    return (
      <article className="prose-article">
        <Markdown
          components={{
            a: ({ href, children }) => {
              const m = href?.match(/^#cite-(\d+)-(\d+)$/);
              if (m) {
                occurrence = Number(m[2]);
                return <Chip n={Number(m[1])} claim={claims[occurrence]} onOpen={onOpen} />;
              }
              return <a href={href} target="_blank" rel="noreferrer" className="text-iris-300 underline">{children as ReactNode}</a>;
            },
          }}
        >
          {linkCitations(piece.final_text)}
        </Markdown>
      </article>
    );
  }

  if (piece.format === "linkedin") {
    return (
      <div className="mx-auto max-w-xl rounded-2xl border border-white/10 bg-ink-900/70 p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Avatar />
            <div>
              <div className="text-sm font-semibold text-white">You</div>
              <div className="text-xs text-white/40">Now · 🌐</div>
            </div>
          </div>
          <Counter n={piece.final_text.length} max={1300} />
        </div>
        <div className="whitespace-pre-wrap text-[15px] leading-relaxed text-white/85">
          <RichText text={piece.final_text} start={0} claims={claims} onOpen={onOpen} />
        </div>
      </div>
    );
  }

  // X thread: one card per post, joined by a thread line
  const posts = piece.final_text.split(/\n\n+/).filter((p) => p.trim());
  let start = 0;
  return (
    <ol className="mx-auto max-w-xl">
      {posts.map((post, i) => {
        const s = start;
        start += post.match(/\[\d+\]/g)?.length ?? 0;
        return (
          <li key={i} className="relative flex gap-3 pb-4">
            {i < posts.length - 1 && <span className="absolute top-12 bottom-0 left-5 w-px bg-white/15" />}
            <Avatar />
            <div className="min-w-0 flex-1 rounded-2xl border border-white/10 bg-ink-900/70 p-4">
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-sm"><b className="text-white">You</b> <span className="text-white/35">@you</span></span>
                <span className="flex items-center gap-1.5">
                  <Counter n={xLength(post)} max={280} />
                  <CopyPost text={post} n={i + 1} />
                </span>
              </div>
              <p className="text-[15px] leading-relaxed text-white/85">
                <RichText text={post} start={s} claims={claims} onOpen={onOpen} />
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
