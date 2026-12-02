import type { BadgeTone } from "@/components/ui";

export const DOC_STATUS: Record<string, { label: string; tone: BadgeTone }> = {
  queued: { label: "Queued", tone: "neutral" },
  extracting: { label: "Extracting", tone: "info" },
  normalizing: { label: "Normalizing", tone: "info" },
  chunking: { label: "Chunking", tone: "info" },
  embedding: { label: "Embedding", tone: "info" },
  indexing: { label: "Indexing", tone: "info" },
  ready: { label: "Ready", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
  stale: { label: "Stale", tone: "warning" },
};

export function docStatus(s: string): { label: string; tone: BadgeTone } {
  return DOC_STATUS[s] ?? { label: s, tone: "neutral" };
}

export const PROCESSING = new Set([
  "queued",
  "extracting",
  "normalizing",
  "chunking",
  "embedding",
  "indexing",
]);

export const SOURCE_LABEL: Record<string, string> = {
  pdf: "PDF",
  docx: "Word",
  txt: "Text file",
  markdown: "Markdown",
  csv: "CSV",
  html: "HTML",
  text: "Pasted text",
};

export const JOB_STATUS: Record<string, { label: string; tone: BadgeTone }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "info" },
  succeeded: { label: "Succeeded", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  dead: { label: "Gave up", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const ACCEPT = ".pdf,.docx,.txt,.md,.markdown,.csv,.html,.htm";

export function bytes(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
