"use client";

import { useEffect } from "react";

/**
 * Permissions-Policy is fixed when a document loads. Only the dialer and the Voice Lab
 * are served with `microphone=(self)`, so reaching them by client-side navigation from
 * another page keeps the old document's `microphone=()` and getUserMedia fails.
 * This hook reloads such pages once so the browser applies the right policy.
 */
type PolicyDoc = Document & {
  permissionsPolicy?: { allowsFeature(feature: string): boolean };
  featurePolicy?: { allowsFeature(feature: string): boolean };
};

export function micAllowedByPolicy(doc: Document = document): boolean | null {
  const p = (doc as PolicyDoc).permissionsPolicy ?? (doc as PolicyDoc).featurePolicy;
  return p ? p.allowsFeature("microphone") : null; // null = browser cannot tell
}

const KEY = "kvl:mic-policy-reload";

export function useMicPolicyDocument(): void {
  useEffect(() => {
    if (micAllowedByPolicy() !== false) {
      try {
        sessionStorage.removeItem(KEY);
      } catch {
        /* storage unavailable */
      }
      return;
    }
    try {
      if (sessionStorage.getItem(KEY) === location.pathname) return; // already tried: avoid loops
      sessionStorage.setItem(KEY, location.pathname);
    } catch {
      return;
    }
    location.reload();
  }, []);
}
