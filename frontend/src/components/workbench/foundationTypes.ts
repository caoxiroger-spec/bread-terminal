import type { CaseName, Cell } from "./types";

export type Target = { before: number; after: number; formula: string };
export type Suggestion = {
  suggestion_id: string;
  status: string;
  cell_key: string;
  revision: number;
  targets: Partial<Record<CaseName, Target>>;
  updated_at?: string;
  evidence?: { source_url?: string };
};
export type Point = { value?: number | null; date?: string; source?: string; error?: string };
export type Basis = {
  field_key?: string | null;
  relevant_reason?: string;
  relevant_evidence?: string;
  attribution?: string | null;
  gap?: string | null;
  omitted_unrelated?: boolean;
};
export type PublicReference = {
  value?: number | null;
  unit?: string;
  source?: string;
  source_url?: string;
  filing_url?: string;
  benchmark_source_url?: string;
  observed_at?: string;
  published_at?: string;
  period?: string;
  retrieved_at?: string;
  last_checked_at?: string;
  frequency?: string;
  method?: string;
  stale?: boolean;
  error?: string;
  can_adopt?: boolean;
  inputs?: Record<
    string,
    { value: number; source?: string; source_url?: string; observed_at?: string; method?: string }
  >;
};
export type FoundationRow = Cell & {
  basis?: Basis;
  public_reference?: PublicReference;
  model_basis_status?: string;
};
export type Foundation = {
  revision: number;
  rows: FoundationRow[];
  items: Suggestion[];
  policy_rule: string;
  retrieved_at: string;
  revision_note?: {
    updated_at?: string | null;
    revision?: number;
    available?: boolean;
    display?: string;
  };
  rates: {
    ust10y?: Point;
    china_10y?: Point;
    fed_funds?: { lower?: number; upper?: number; date?: string; error?: string };
    error?: string;
  };
  events: {
    items?: {
      title: string;
      url: string;
      published?: string;
      description?: string;
      decision?: { excerpt?: string; action?: string };
    }[];
    error?: string;
  };
};
