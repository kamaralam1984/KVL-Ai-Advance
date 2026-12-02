import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { DocumentDetail } from "@/features/knowledge/document-detail";

export const metadata: Metadata = { title: "Knowledge document" };

export default async function Page({ params }: { params: Promise<{ documentId: string }> }) {
  const { documentId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Brain", href: "/knowledge" }, { label: "Document" }]}
        title="Document"
        description="Versions, processing jobs and the extracted text the AI can cite."
      />
      <DocumentDetail documentId={documentId} />
    </div>
  );
}
