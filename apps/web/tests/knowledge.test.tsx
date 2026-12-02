import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CollectionDetail } from "@/features/knowledge/collection-detail";
import { DocumentDetail } from "@/features/knowledge/document-detail";
import { KnowledgeWorkspace } from "@/features/knowledge/knowledge-workspace";
import { api, ApiError } from "@/lib/api/client";
import type { KbCollection, KbDocument, KbDocumentDetail, KbOverview } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = ["tenant.read", "kb.view", "kb.manage", "kb.diagnostics"];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const OVERVIEW: KbOverview = {
  collections: 1,
  documents: 3,
  by_status: { ready: 2, failed: 1 },
  failed_jobs: 1,
  last_updated: "2026-11-30T10:00:00Z",
  storage_bytes: 2048,
  embeddings: {
    provider: "voyage",
    model: "voyage-3.5",
    dimension: 1024,
    configured: false,
    semantic_search: false,
    reason: "VOYAGE_API_KEY is not set: search is keyword-only.",
  },
  capabilities: {},
  url_ingestion: false,
  limits: {
    max_upload_bytes: 15728640,
    max_pages: 500,
    max_csv_rows: 5000,
    max_chunk_tokens: 350,
    chunk_overlap_tokens: 40,
    max_text_chars: 500000,
  },
};
const COL: KbCollection = {
  id: "c1",
  name: "Product FAQ",
  description: "Answers for customers",
  purpose: null,
  language: "multi",
  status: "active",
  access: "restricted",
  documents: 3,
  chunks: 12,
  by_status: { ready: 2, extracting: 1 },
  last_updated: "2026-11-30T10:00:00Z",
  created_at: "2026-11-30T09:00:00Z",
  member_ids: [],
};
const DOC: KbDocument = {
  id: "d1",
  collection_id: "c1",
  title: "Warranty policy",
  source_type: "pdf",
  source_name: "warranty.pdf",
  status: "ready",
  language: null,
  tags: ["support"],
  priority: 70,
  review_by: null,
  size_bytes: 4096,
  safe_error: null,
  archived: false,
  has_searchable_version: true,
  created_at: "2026-11-30T09:00:00Z",
  updated_at: "2026-11-30T10:00:00Z",
};

function mockKb(over: Record<string, unknown> = {}) {
  const fake = {
    overview: vi.fn().mockResolvedValue(OVERVIEW),
    collections: vi.fn().mockResolvedValue([COL]),
    collection: vi.fn().mockResolvedValue(COL),
    documents: vi.fn().mockResolvedValue({ items: [DOC], total: 1, page: 1, page_size: 100 }),
    search: vi.fn().mockResolvedValue({
      hits: [
        {
          chunk_id: "k1",
          document_id: "d1",
          collection_id: "c1",
          title: "Warranty policy",
          collection: "Product FAQ",
          snippet: "Purifiers carry a two year warranty.",
          anchor: "p.2",
          priority: 70,
          updated_at: "2026-11-30T10:00:00Z",
          stale: true,
          score: 0.0164,
        },
      ],
      mode: "hybrid",
      semantic_available: false,
      degraded_reason: "Semantic search is off (VOYAGE_API_KEY is not set); keyword results only.",
    }),
    upload: vi.fn(),
    paste: vi.fn(),
    document: vi.fn(),
    preview: vi.fn().mockResolvedValue({
      text: "Purifiers carry a two year warranty.",
      chunks: 1,
      truncated: false,
      version: 2,
    }),
    retryJob: vi.fn().mockResolvedValue({}),
    ...over,
  };
  vi.spyOn(api, "knowledge").mockReturnValue(fake as unknown as ReturnType<typeof api.knowledge>);
  return fake;
}

describe("Knowledge workspace", () => {
  it("is hidden without knowledge access", () => {
    mockKb();
    renderWithProviders(<KnowledgeWorkspace />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText(/isn't available for your role/)).toBeInTheDocument();
  });

  it("states keyword-only search honestly and lists collections", async () => {
    mockKb();
    renderWithProviders(<KnowledgeWorkspace />, "online", { me: me() });
    expect(
      await screen.findByText(/VOYAGE_API_KEY is not set: search is keyword-only\./),
    ).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "Collections" });
    expect(within(list).getByRole("link", { name: "Product FAQ" })).toHaveAttribute(
      "href",
      "/knowledge/collections/c1",
    );
    expect(within(list).getByText("Restricted")).toBeInTheDocument();
    expect(within(list).getByText("1 processing")).toBeInTheDocument();
  });

  it("searches and shows anchors, freshness and the degraded mode", async () => {
    const fake = mockKb();
    const user = userEvent.setup();
    renderWithProviders(<KnowledgeWorkspace />, "online", { me: me() });
    await user.type(
      await screen.findByRole("textbox", { name: "Search the knowledge base" }),
      "warranty",
    );
    await user.click(screen.getByRole("button", { name: "Search" }));
    const results = await screen.findByRole("list", { name: "Search results" });
    expect(within(results).getByText(/p\.2/)).toBeInTheDocument();
    expect(within(results).getByText("Review due")).toBeInTheDocument();
    expect(screen.getByText(/keyword results only/)).toBeInTheDocument();
    expect(fake.search).toHaveBeenCalledWith({ query: "warranty", mode: "hybrid", limit: 10 });
  });
});

describe("Collection detail", () => {
  it("shows duplicates and lets the user add anyway", async () => {
    const dup = new ApiError(
      "http",
      "This content is already in the knowledge base.",
      409,
      "kb_duplicate",
      null,
      {
        documents: [{ id: "d1", title: "Warranty policy" }],
      },
    );
    const fake = mockKb({ paste: vi.fn().mockRejectedValueOnce(dup).mockResolvedValueOnce({}) });
    const user = userEvent.setup();
    renderWithProviders(<CollectionDetail collectionId="c1" />, "online", { me: me() });
    await user.click(await screen.findByRole("button", { name: /Paste text/ }));
    await user.type(screen.getByRole("textbox", { name: "Title" }), "Copy");
    await user.type(screen.getByRole("textbox", { name: "Text" }), "Same content");
    await user.click(screen.getByRole("button", { name: "Add" }));
    const dialog = screen.getByRole("dialog");
    expect(await within(dialog).findByRole("link", { name: "Warranty policy" })).toHaveAttribute(
      "href",
      "/knowledge/documents/d1",
    );
    await user.click(screen.getByRole("checkbox", { name: /Add it anyway/ }));
    await user.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() =>
      expect(fake.paste).toHaveBeenLastCalledWith(
        expect.objectContaining({ allow_duplicate: true }),
      ),
    );
  });
});

describe("Document detail", () => {
  it("shows extraction warnings, the searchable version and retries a failed job", async () => {
    const detail: KbDocumentDetail = {
      document: DOC,
      versions: [
        {
          id: "v2",
          version_number: 2,
          status: "ready",
          size_bytes: 4096,
          chunk_count: 3,
          extraction: {
            warnings: [
              "No text found on page(s) 3: scanned pages need OCR, which is not available yet.",
            ],
          },
          processing_version: "x1+c1",
          embedding_model: null,
          current: true,
          created_at: "2026-11-30T10:00:00Z",
          ready_at: "2026-11-30T10:01:00Z",
        },
        {
          id: "v1",
          version_number: 1,
          status: "superseded",
          size_bytes: 4000,
          chunk_count: 0,
          extraction: {},
          processing_version: "x1+c1",
          embedding_model: null,
          current: false,
          created_at: "2026-11-29T10:00:00Z",
          ready_at: null,
        },
      ],
      jobs: [
        {
          id: "j1",
          document_id: "d1",
          job_type: "ingest",
          status: "dead",
          stage: "embedding",
          attempt_count: 3,
          max_attempts: 3,
          error_code: "unavailable",
          safe_error: "The embedding service is unavailable.",
          stage_timestamps: {},
          created_at: "2026-11-30T09:00:00Z",
          updated_at: "2026-11-30T09:05:00Z",
        },
      ],
    };
    const fake = mockKb({ document: vi.fn().mockResolvedValue(detail) });
    const user = userEvent.setup();
    renderWithProviders(<DocumentDetail documentId="d1" />, "online", { me: me() });
    expect(await screen.findByText(/scanned pages need OCR/)).toBeInTheDocument();
    expect(screen.getByText("Searchable", { selector: "span" })).toBeInTheDocument();
    expect(await screen.findByText("Purifiers carry a two year warranty.")).toBeInTheDocument();
    const jobs = screen.getByRole("list", { name: "Processing jobs" });
    expect(within(jobs).getByText("Gave up")).toBeInTheDocument();
    await user.click(within(jobs).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(fake.retryJob).toHaveBeenCalledWith("j1"));
  });
});
