import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CollectionDetail } from "@/features/knowledge/collection-detail";

export const metadata: Metadata = { title: "Knowledge collection" };

export default async function Page({ params }: { params: Promise<{ collectionId: string }> }) {
  const { collectionId } = await params;
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Brain", href: "/knowledge" }, { label: "Collection" }]}
        title="Collection"
        description="Documents in this collection, their processing status and actions."
      />
      <CollectionDetail collectionId={collectionId} />
    </div>
  );
}
