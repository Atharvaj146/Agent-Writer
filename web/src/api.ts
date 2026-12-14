import type {
  ExampleSummary, Format, Inputs, Outline, Piece, RunResult, Source, StepEvent, TraceEntry,
} from "./types";

const KEY_STORAGE = "agentwriter.groqKey";

export const getOwnKey = () => localStorage.getItem(KEY_STORAGE) ?? "";
export const setOwnKey = (key: string) =>
  key ? localStorage.setItem(KEY_STORAGE, key.trim()) : localStorage.removeItem(KEY_STORAGE);

const DEVTO_STORAGE = "agentwriter.devtoKey";
export const getDevtoKey = () => localStorage.getItem(DEVTO_STORAGE) ?? "";
export const setDevtoKey = (key: string) =>
  key ? localStorage.setItem(DEVTO_STORAGE, key.trim()) : localStorage.removeItem(DEVTO_STORAGE);

export class ApiError extends Error {
  constructor(public code: string, message: string, public retryAfter?: number) {
    super(message);
  }
}

function headers(): HeadersInit {
  const h: Record<string, string> = { "content-type": "application/json" };
  const key = getOwnKey();
  if (key) h["x-groq-key"] = key; // sent only to our own API, never stored server-side
  return h;
}

async function asJson<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = body?.error;
    if (err) throw new ApiError(err.code, err.message, err.retry_after);
    if (res.status === 422) throw new ApiError("invalid", "Please check the topic and options.");
    throw new ApiError("http", `Request failed (${res.status}).`);
  }
  return body as T;
}

export interface Health {
  status: string;
  version: string;
  providers: Record<string, boolean>;
  limits: { llm_calls_per_run: number; max_revisions: number; runs_per_hour: number };
}

export const getHealth = () => fetch("/api/health").then((r) => asJson<Health>(r));

export const listExamples = () =>
  fetch("/api/examples").then((r) => asJson<ExampleSummary[]>(r));

export const getExample = (id: string) =>
  fetch(`/api/examples/${encodeURIComponent(id)}`).then((r) => asJson<RunResult>(r));

export const plan = (inputs: Inputs) =>
  fetch("/api/plan", { method: "POST", headers: headers(), body: JSON.stringify(inputs) })
    .then((r) => asJson<{ outline: Outline; trace: TraceEntry[]; llm_calls: number }>(r));

export const repurpose = (result: RunResult, target: Format) => {
  const piece = {
    topic: result.topic, audience: result.audience, tone: result.tone, format: result.format,
    draft: result.draft, facts: result.facts, outline: result.outline,
  };
  return fetch("/api/repurpose", {
    method: "POST", headers: headers(), body: JSON.stringify({ piece, target }),
  }).then((r) => asJson<Piece>(r));
};

/** Create a dev.to draft with the visitor's own dev.to key (sent only to our API, never stored). */
export const publishDevto = (title: string, text: string, sources: Source[]) =>
  fetch("/api/publish/devto", {
    method: "POST",
    headers: { "content-type": "application/json", "x-devto-key": getDevtoKey() },
    body: JSON.stringify({ title, text, sources }),
  }).then((r) => asJson<{ url: string; edit_url: string }>(r));

export interface WriteHandlers {
  onStart?: (d: { run_id: string; budget: number; max_revisions: number }) => void;
  onActive: (node: string) => void;
  onStep: (d: StepEvent) => void;
  onResult: (d: RunResult) => void;
}

/** Parse a text/event-stream body into (event, data) pairs. */
export function parseSSE(buffer: string): { events: [string, string][]; rest: string } {
  const events: [string, string][] = [];
  const blocks = buffer.split(/\r?\n\r?\n/);
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let event = "message";
    const data: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (data.length) events.push([event, data.join("\n")]);
  }
  return { events, rest };
}

/** POST the approved outline and stream agent steps until the result arrives. */
export async function write(
  inputs: Inputs, outline: Outline, edited: boolean, h: WriteHandlers, signal?: AbortSignal,
): Promise<void> {
  const res = await fetch("/api/write", {
    method: "POST", headers: headers(), signal,
    body: JSON.stringify({ ...inputs, outline, edited }),
  });
  if (!res.ok || !res.body) await asJson(res); // throws ApiError
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let done = false;
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) break;
    const parsed = parseSSE(buffer + chunk.value);
    buffer = parsed.rest;
    for (const [event, raw] of parsed.events) {
      const data = JSON.parse(raw);
      if (event === "start") h.onStart?.(data);
      else if (event === "active") h.onActive(data.node);
      else if (event === "step") h.onStep(data);
      else if (event === "result") { h.onResult(data); done = true; }
      else if (event === "error") throw new ApiError(data.code, data.message);
    }
  }
  if (!done) throw new ApiError("disconnected", "The connection dropped before the agents finished. Please retry.");
}
