import { cn } from "@/lib/utilities/cn";

export function Spinner({
  size = "md",
  label = "Loading",
  className,
}: {
  size?: "sm" | "md" | "lg";
  label?: string;
  className?: string;
}) {
  const px = { sm: "size-3.5 border-2", md: "size-5 border-2", lg: "size-8 border-[3px]" }[size];
  return (
    <span role="status" className={cn("inline-flex items-center", className)}>
      <span
        aria-hidden="true"
        className={cn(
          px,
          "animate-spin rounded-full border-current border-r-transparent opacity-80",
        )}
      />
      <span className="sr-only">{label}</span>
    </span>
  );
}
