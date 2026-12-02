import { Skeleton } from "@/components/ui";

export default function Loading() {
  return (
    <div
      className="mx-auto flex max-w-[1680px] flex-col gap-4"
      aria-busy="true"
      aria-label="Loading page"
    >
      <Skeleton tone="shell" className="h-8 w-56" />
      <Skeleton tone="shell" className="h-56 w-full" />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} tone="shell" className="h-20" />
        ))}
      </div>
    </div>
  );
}
