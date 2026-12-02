import { useId } from "react";

/**
 * Exposes why a control is disabled to assistive tech via aria-describedby
 * (aria-description has poor support). Render `node` next to the control.
 */
export function useDisabledReason(reason: string | undefined, existing?: string) {
  const id = useId();
  if (!reason) return { describedBy: existing, node: null };
  return {
    describedBy: [existing, id].filter(Boolean).join(" "),
    node: (
      <span id={id} className="sr-only">
        {reason}
      </span>
    ),
  };
}
