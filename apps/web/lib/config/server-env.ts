import { z } from "zod";

/**
 * Server-only runtime configuration (read per request, never bundled for the browser).
 * Import only from route handlers, proxy.ts and server components.
 */
const serverEnvSchema = z.object({
  API_INTERNAL_URL: z
    .url({ message: "API_INTERNAL_URL must be an absolute URL" })
    .default("http://localhost:8000")
    .transform((v) => v.replace(/\/+$/, "")),
});

export type ServerEnv = z.infer<typeof serverEnvSchema>;

export function getServerEnv(raw: Record<string, string | undefined> = process.env): ServerEnv {
  const result = serverEnvSchema.safeParse({ API_INTERNAL_URL: raw.API_INTERNAL_URL || undefined });
  if (!result.success) {
    throw new Error(`Invalid server configuration: ${z.prettifyError(result.error)}`);
  }
  return result.data;
}
