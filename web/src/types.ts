export type Format = "blog" | "linkedin" | "x_thread";

export interface Inputs {
  topic: string;
  audience: string;
  format: Format;
  tone: string;
}

export interface Section {
  heading: string;
  key_points: string[];
}

export interface Outline {
  title: string;
  hook: string;
  sections: Section[];
  search_queries: string[];
}

export interface TraceEntry {
  agent: string;
  model: string;
  calls: number;
  tokens: number;
  seconds: number;
  cached: boolean;
  note: string;
}

export interface Fact {
  id: number;
  fact: string;
  source_url: string;
  title: string;
  snippet: string;
}

export interface Source {
  n: number;
  url: string;
  title: string;
}

export type ClaimStatus = "supported" | "flagged" | "unchecked";

export interface Claim {
  text: string;
  cites: number[];
  status: ClaimStatus;
}

export interface EvidenceSource extends Source {
  facts: { id: number; fact: string; snippet: string }[];
}

export interface Evidence {
  claims: Claim[];
  sources: EvidenceSource[];
  stats: {
    sentences: number;
    factual_sentences: number;
    cited_factual: number;
    coverage: number;
    cited_sentences: number;
    flagged: number;
    supported: number;
  };
}

export interface Feedback {
  unsupported_claims: string[];
  issues: string[];
  score: number | null;
  pass: boolean;
  unavailable?: boolean;
}

/** One finished piece in one format. */
export interface Piece {
  format: Format;
  final_text: string;
  sources: Source[];
  evidence: Evidence;
  markdown: string;
  draft: string;
  llm_calls: number;
  trace: TraceEntry[];
  feedback?: Feedback | null;
  issues?: string[];
}

/** A full pipeline result (the original piece plus run metadata). */
export interface RunResult extends Piece {
  topic: string;
  audience: string;
  tone: string;
  outline: Outline;
  facts: Fact[];
  feedback: Feedback | null;
  revision_count: number;
}

export interface StepEvent {
  node: string;
  trace: TraceEntry[];
  revision: number;
  llm_calls: number;
  feedback?: Feedback | null;
}

export interface ExampleSummary {
  id: string;
  topic: string;
  format: Format;
  audience: string;
  score: number | null;
  sources: number;
}
