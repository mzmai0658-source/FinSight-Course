import type { FinancialMaterial } from "@/services/api";
export interface Report extends FinancialMaterial {
  industry: string;
  chunks: number;
  verified: number;
  unverified: number;
  derived: number;
  ocr: boolean;
  textOrigin?: string;
  sourceUrl?: string;
}
export interface Catalog {
  active: string;
  versions: Array<{
    changes?: {
      coreVerified: number;
      coreTotal: number;
      company: string;
      newBindings: number;
    };
    version: string;
    dataset: string;
    companies: number;
    reports: number;
    facts: number;
    vectors?: number;
    chunks?: number;
  }>;
  reports: Report[];
  processing: Array<{ pages: number; report_id: string; state: string }>;
}
export interface Group {
  cause_success?: number | null;
  gap_disclosed?: number | null;
  correct_gap?: number | null;
  partial?: number | null;
  hallucination?: number | null;
  mode: string;
  n: number;
  errors: number;
  pending: number;
  calls: number;
  tokens: number;
  mean_ms: number;
  p50: number;
  p95: number;
  complete: number | null;
  provisional?: number;
  numeric?: number;
  citation?: number;
  context?: number;
  refusal?: number;
  unsupported_proxy?: number;
  hit5?: number;
  recall5?: number;
  recall10?: number;
  mrr10?: number;
  intercept?: number;
  false_positive?: number;
  exposure?: number;
  dialogue?: number;
  wrong_inheritance?: number;
}
export interface Run {
  unconfirmed?: number;
  suite?: string;
  review_status?: string;
  scorer_version?: string;
  rescored?: boolean;
  kind: string;
  run_id: string;
  model: string;
  version_label: string;
  embedding: string;
  temperature: number;
  total: number;
  count: number;
  started: string;
  state: string;
  groups: Group[];
  source: string;
  dataset: string;
  scorer: string;
  human_review?: string;
}
export interface RecordRow {
  embedding_tokens?: number;
  embedding_requests?: number;
  chart?: boolean;
  id: string;
  mode: string;
  question: string;
  answer: string;
  error?: string;
  category: string;
  tokens: number | null;
  input_tokens: number;
  output_tokens: number;
  cost: number | null;
  cost_min?: number;
  ms: number;
  turn: number;
  route?: string;
  prediction?: number;
  trace?: import("./api").CourseTrace[];
  scores: Record<
    string,
    boolean | number | string | null | Record<string, boolean>
  >;
  reasons?: string[];
}
export interface ModelStatus {
  classification?: {
    n: number;
    groups: Record<
      string,
      { accuracy: number; macro_f1: number; missing: number }
    >;
  };
  model: string;
  embedding: string;
  configured: boolean;
  ocr: string;
  pricing: boolean;
  gates: Record<string, { passed: boolean; reason: string }>;
  bert?: {
    mean_f1: number;
    sd_f1: number;
    selected: number;
    config: { reviewed: number };
    results: Array<{
      seed: number;
      started: number;
      seconds: number;
      history: Array<{
        epoch: number;
        loss: number;
        validation_loss: number;
        f1: number;
      }>;
      test: {
        accuracy: number;
        f1: number;
        matrix: number[][];
        report: Record<string, { precision: number; recall: number }>;
      };
      validation: { f1: number };
    }>;
  };
}
export interface Rank {
  ms: number;
  target: number | null;
  hits: Array<{
    id: string;
    page: number;
    rank: number;
    text: string;
    score: number;
    company: string;
  }>;
}
