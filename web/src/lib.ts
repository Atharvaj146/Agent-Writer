import type { Claim, ClaimStatus, Format, RunResult, Source } from "./types";

export const AGENTS = [
  { node: "planner", label: "Planner", role: "Outlines the piece and drafts search queries" },
  { node: "approve_outline", label: "You", role: "Approve or edit the plan before research" },
  { node: "researcher", label: "Researcher", role: "Searches the web & Wikipedia, extracts facts" },
  { node: "writer", label: "Writer", role: "Drafts from verified facts, citing every claim" },
  { node: "critic", label: "Fact-checker", role: "Checks each claim against its source" },
  { node: "editor", label: "Editor", role: "Formats for the platform, builds the sources" },
] as const;

export type AgentNode = (typeof AGENTS)[number]["node"];

export const TRACE_TO_NODE: Record<string, AgentNode> = {
  planner: "planner", human: "approve_outline", researcher: "researcher",
  writer: "writer", critic: "critic", editor: "editor",
};

export const FORMAT_META: Record<Format, { label: string; short: string; spec: string }> = {
  blog: { label: "Blog post", short: "Blog", spec: "600–900 words · Markdown" },
  linkedin: { label: "LinkedIn post", short: "LinkedIn", spec: "≤ 1,300 characters · hook first" },
  x_thread: { label: "X thread", short: "X thread", spec: "5–8 posts · ≤ 280 each" },
};

export const TONES = ["informative", "conversational", "professional", "enthusiastic", "witty"];

export const IDEAS = [
  "How CRISPR gene editing works",
  "Why small language models are winning in enterprises",
  "What the James Webb telescope has discovered",
  "Are four-day work weeks good for business?",
];

const CITE = /\[(\d+)\]/g;

/**
 * Map each citation occurrence (in reading order) to the claim it belongs to, so a chip
 * can show that sentence's verdict. Returns [] if the text and claims don't line up.
 */
export function citationClaims(text: string, claims: Claim[]): (Claim | undefined)[] {
  const flat: Claim[] = [];
  for (const c of claims) for (let i = 0; i < c.cites.length; i++) flat.push(c);
  const occurrences = text.match(CITE)?.length ?? 0;
  return occurrences === flat.length ? flat : [];
}

/** Turn "[3]" into markdown links "[3](#cite-3-<occurrence>)" for the blog renderer. */
export function linkCitations(markdown: string): string {
  let i = 0;
  return markdown.replace(CITE, (_m, n) => `[${n}](#cite-${n}-${i++})`);
}

/** Split plain text into text / citation tokens, numbering citations in reading order. */
export function tokenize(text: string, start = 0):
  { tokens: ({ t: "text"; v: string } | { t: "cite"; n: number; i: number })[]; next: number } {
  const tokens: ({ t: "text"; v: string } | { t: "cite"; n: number; i: number })[] = [];
  let last = 0;
  let i = start;
  for (const m of text.matchAll(CITE)) {
    if (m.index! > last) tokens.push({ t: "text", v: text.slice(last, m.index) });
    tokens.push({ t: "cite", n: Number(m[1]), i: i++ });
    last = m.index! + m[0].length;
  }
  if (last < text.length) tokens.push({ t: "text", v: text.slice(last) });
  return { tokens, next: i };
}

export const STATUS_META: Record<ClaimStatus, { label: string; tone: string }> = {
  supported: { label: "Supported by source", tone: "emerald" },
  flagged: { label: "Flagged by fact-checker", tone: "amber" },
  unchecked: { label: "Not fact-checked", tone: "slate" },
};

export const host = (url: string) => url.replace(/^https?:\/\/(www\.)?/, "").split("/")[0];

export const slug = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50) || "content";

export function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  URL.revokeObjectURL(url);
}

// ---- library: recent results kept in this browser only ----
const LIB = "agentwriter.library";
export interface LibraryItem { id: string; savedAt: number; result: RunResult }

export function loadLibrary(): LibraryItem[] {
  try { return JSON.parse(localStorage.getItem(LIB) ?? "[]"); } catch { return []; }
}

export function saveToLibrary(result: RunResult): LibraryItem[] {
  const items = [{ id: crypto.randomUUID(), savedAt: Date.now(), result },
    ...loadLibrary()].slice(0, 8);
  try { localStorage.setItem(LIB, JSON.stringify(items)); } catch { /* storage full */ }
  return items;
}

export function removeFromLibrary(id: string): LibraryItem[] {
  const items = loadLibrary().filter((x) => x.id !== id);
  localStorage.setItem(LIB, JSON.stringify(items));
  return items;
}

// ---- publishing helpers ----
const URL_RE = /https?:\/\/\S+/g;

/** Length as X counts it: every link is 23 characters, whatever its real length. */
export const xLength = (text: string) => text.replace(URL_RE, "x".repeat(23)).length;

export const threadPosts = (text: string) => text.split(/\n\n+/).map((p) => p.trim()).filter(Boolean);

/** Source links as extra X posts ("Sources 1/2 …"), each within 280 characters. */
export function xSourcePosts(sources: Source[]): string[] {
  const lines = sources.map((s) => `[${s.n}] ${s.url}`);
  const posts: string[][] = [];
  for (const line of lines) {
    const cur = posts[posts.length - 1];
    if (cur && xLength(["Sources 99/99", ...cur, line].join("\n")) <= 280) cur.push(line);
    else posts.push([line]);
  }
  return posts.map((p, i) =>
    [posts.length > 1 ? `Sources ${i + 1}/${posts.length}` : "Sources", ...p].join("\n"));
}

/** A LinkedIn post with its numbered sources underneath. */
export const linkedinText = (text: string, sources: Source[]) =>
  sources.length ? `${text}\n\nSources:\n${sources.map((s) => `[${s.n}] ${s.url}`).join("\n")}` : text;

/** Open the platform's own composer, pre-filled: the user reviews and clicks Post there. */
export const xIntent = (text: string) => `https://x.com/intent/post?text=${encodeURIComponent(text)}`;
export const linkedinIntent = (text: string) =>
  `https://www.linkedin.com/feed/?shareActive=true&text=${encodeURIComponent(text)}`;
