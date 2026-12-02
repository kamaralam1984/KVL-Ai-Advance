import { z } from "zod";

import {
  anCatalogSchema,
  anDashboardSchema,
  anDqSchema,
  billAdminOverviewSchema,
  dataRequestSchema,
  mfaStatusSchema,
  opsAuditSchema,
  opsBackupsSchema,
  opsChecklistSchema,
  opsFindingSchema,
  opsHealthSchema,
  opsIncidentSchema,
  opsReleaseSchema,
  privacyOverviewSchema,
  privacySettingsSchema,
  billAdminTenantSchema,
  billInvoiceDetailSchema,
  billInvoiceSchema,
  billOverviewSchema,
  billPlansSchema,
  billPreviewSchema,
  billProfileSchema,
  billUsageDetailSchema,
  anReportSchema,
  anResultSchema,
  notificationsSchema,
  wfApprovalSchema,
  wfCatalogSchema,
  wfDetailSchema,
  wfExecutionSchema,
  wfMetricsSchema,
  wfSummarySchema,
  intelCallsSchema,
  intelCategorySchema,
  intelCoachingSchema,
  intelDetailSchema,
  intelJobSchema,
  intelOverviewSchema,
  intelReviewSchema,
  intelScorecardSchema,
  intelSearchSchema,
  intelSettingsSchema,
  intelTranscriptSchema,
  ccAssistSchema,
  ccDispositionSchema,
  ccEventsSchema,
  ccFollowUpsSchema,
  ccHistorySchema,
  ccPresenceSchema,
  ccQueueSchema,
  ccRecordingSchema,
  ccSettingsSchema,
  ccSupervisorSchema,
  ccTeamSchema,
  ccWorkspaceSchema,
  voiceCloneProgressSchema,
  voiceCloneProjectSchema,
  voiceCloneRecordingSchema,
  execAttemptSchema,
  execConsoleSchema,
  execEventSchema,
  execJobSchema,
  execLimitsSchema,
  execPreviewSchema,
  execRouteSchema,
  execRunSchema,
  acceptedSchema,
  activityFeedSchema,
  assigneeSchema,
  bulkResultSchema,
  crmOverviewSchema,
  customFieldSchema,
  importErrorSchema,
  importJobSchema,
  importPreviewSchema,
  leadActivitySchema,
  leadListSchema,
  uiPreferencesResponseSchema,
  type UiPreferences,
  leadSchema,
  noteSchema,
  tagSchema,
  tagWithUsageSchema,
  apiErrorSchema,
  chartSchema,
  type DashboardRange,
  healthSchema,
  invitationListSchema,
  invitationPreviewSchema,
  meSchema,
  memberListSchema,
  overviewSchema,
  readinessSchema,
  revokeAllSchema,
  securityEventListSchema,
  sessionListSchema,
  slugCheckSchema,
  systemHealthSchema,
  statusSchema,
  tenantAuditListSchema,
  tenantDetailSchema,
  tenantListSchema,
  tenantRoleListSchema,
  unavailableWidgetSchema,
  versionSchema,
  callDetailSchema,
  callListSchema,
  callSchema,
  diagnosticsSchema,
  liveCallsSchema,
  numberSchema,
  providerSchema,
  providerTypeSchema,
  telephonyAuditEventSchema,
  webhookEventSchema,
  callNoteSchema,
  contactContextSchema,
  destinationCheckSchema,
  dialerCallDetailSchema,
  dialerCallListSchema,
  dialerConfigSchema,
  dialerContactSchema,
  dispositionSchema,
  favoriteSchema,
  followUpSchema,
  softphoneTokenSchema,
  type DialerChannel,
  voiceCheckSchema,
  voiceDiagnosticsSchema,
  voiceEngineSchema,
  voiceSessionDetailSchema,
  voiceSessionListSchema,
  voiceSessionSchema,
  voiceTestCallSchema,
  kbCollectionSchema,
  agentSchema,
  agentDetailSchema,
  agentVersionSchema,
  agentVersionDetailSchema,
  agentDiffSchema,
  bindableVoiceSchema,
  audiencePageSchema,
  campaignActivitySchema,
  campaignApprovalSchema,
  campaignDetailSchema,
  campaignOverviewSchema,
  campaignPolicySchema,
  campaignRowSchema,
  campaignTemplateSchema,
  executionStatusSchema,
  schedulePreviewSchema,
  testAgentSchema,
  testAnnotationSchema,
  testCapabilitiesSchema,
  testCompareSchema,
  testEvaluationSchema,
  testEventSchema,
  testOverviewSchema,
  testRetrievalSchema,
  testRunDetailSchema,
  testRunSchema,
  testScenarioSchema,
  testSessionRowSchema,
  testSessionSchema,
  testSettingsSchema,
  testSuiteSchema,
  previewJobSchema,
  previewUsageSchema,
  voiceCatalogSchema,
  catalogVoiceSchema,
  voiceProfileDetailSchema,
  voiceProfileSchema,
  voiceProfileVersionDetailSchema,
  voiceProfileVersionSchema,
  voiceProviderSchema,
  voiceStudioOverviewSchema,
  agentCatalogSchema,
  agentPreviewSchema,
  kbDiagnosticsSchema,
  kbDocumentDetailSchema,
  kbDocumentListSchema,
  kbJobSchema,
  kbOverviewSchema,
  kbPreviewSchema,
  kbSearchSchema,
} from "./contracts";

export type ApiErrorKind = "network" | "timeout" | "http" | "contract";

/** Normalised client-side error. `message` is always safe to display. */
export class ApiError extends Error {
  constructor(
    readonly kind: ApiErrorKind,
    message: string,
    readonly status?: number,
    readonly code?: string,
    readonly requestId?: string | null,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
  /** HTTP statuses whose body should still be parsed against the schema (e.g. 503 on /ready). */
  acceptStatuses?: number[];
}

export interface ApiClientConfig {
  /** Empty string (default) = same origin, via the Next.js /api/v1 proxy. */
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  /** Returns the CSRF token echoed on state-changing requests. */
  getCsrfToken?: () => string | null;
}

const CSRF_COOKIES = ["__Host-kvl_csrf", "kvl_csrf"];

/** Reads the (intentionally non-HttpOnly) CSRF cookie. Browser only. */
export function readCsrfCookie(cookieString?: string): string | null {
  const source = cookieString ?? (typeof document === "undefined" ? "" : document.cookie);
  const jar = new Map(
    source
      .split(";")
      .map((part) => part.trim().split("="))
      .filter((kv): kv is [string, string] => kv.length >= 2 && Boolean(kv[0]))
      .map(([k, ...rest]) => [k, decodeURIComponent(rest.join("="))]),
  );
  for (const name of CSRF_COOKIES) {
    const value = jar.get(name);
    if (value) return value;
  }
  return null;
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
const noContent = z.undefined();

export function createApiClient({
  baseUrl = "",
  fetchImpl,
  getCsrfToken = readCsrfCookie,
}: ApiClientConfig = {}) {
  const doFetch = fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args));
  const root = `${baseUrl.replace(/\/+$/, "")}/api/v1`;

  async function request<T>(
    method: Method,
    path: string,
    schema: z.ZodType<T>,
    opts: RequestOptions & { body?: unknown; raw?: boolean } = {},
  ): Promise<T> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort("timeout"), opts.timeoutMs ?? 10_000);
    const onAbort = () => controller.abort(opts.signal?.reason);
    opts.signal?.addEventListener("abort", onAbort, { once: true });

    const isForm = typeof FormData !== "undefined" && opts.body instanceof FormData;
    const headers: Record<string, string> = { Accept: opts.raw ? "*/*" : "application/json" };
    if (opts.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
    if (method !== "GET") {
      const csrf = getCsrfToken();
      if (csrf) headers["X-CSRF-Token"] = csrf;
    }

    let res: Response;
    try {
      res = await doFetch(`${root}${path}`, {
        method,
        headers,
        body:
          opts.body === undefined
            ? undefined
            : isForm
              ? (opts.body as FormData)
              : JSON.stringify(opts.body),
        signal: controller.signal,
        cache: "no-store",
        credentials: "same-origin",
      });
    } catch (err) {
      if (controller.signal.aborted && controller.signal.reason === "timeout") {
        throw new ApiError("timeout", "The API did not respond in time.");
      }
      if (opts.signal?.aborted) throw err;
      throw new ApiError("network", "The API is unreachable.");
    } finally {
      clearTimeout(timeout);
      opts.signal?.removeEventListener("abort", onAbort);
    }

    const requestId = res.headers.get("x-request-id");
    if (opts.raw && res.ok) return res as unknown as T;
    let body: unknown;
    if (res.status !== 204) {
      try {
        body = await res.json();
      } catch {
        body = undefined;
      }
    }

    if (!res.ok && !opts.acceptStatuses?.includes(res.status)) {
      const parsed = apiErrorSchema.safeParse(body);
      if (parsed.success) {
        const e = parsed.data.error;
        throw new ApiError(
          "http",
          e.message,
          res.status,
          e.code,
          e.request_id ?? requestId,
          e.details,
        );
      }
      throw new ApiError(
        "http",
        `Request failed (HTTP ${res.status}).`,
        res.status,
        undefined,
        requestId,
      );
    }

    const parsed = schema.safeParse(body);
    if (!parsed.success) {
      throw new ApiError(
        "contract",
        "The API returned an unexpected response.",
        res.status,
        undefined,
        requestId,
      );
    }
    return parsed.data;
  }

  const t = encodeURIComponent;
  const get = <T>(path: string, schema: z.ZodType<T>, o?: RequestOptions) =>
    request("GET", path, schema, o);
  const post = <T>(path: string, schema: z.ZodType<T>, body?: unknown, o?: RequestOptions) =>
    request("POST", path, schema, { ...o, body });

  return {
    // ---- system (Phase 1) ----
    health: (o?: RequestOptions) => get("/health", healthSchema, o),
    ready: (o?: RequestOptions) => get("/ready", readinessSchema, { acceptStatuses: [503], ...o }),
    version: (o?: RequestOptions) => get("/version", versionSchema, o),

    // ---- auth (Phase 2) ----
    register: (b: { full_name: string; email: string; password: string }) =>
      post("/auth/register", acceptedSchema, b),
    verifyEmail: (token: string) => post("/auth/verify-email", statusSchema, { token }),
    resendVerification: (email: string) =>
      post("/auth/resend-verification", acceptedSchema, { email }),
    login: (b: { email: string; password: string }) => post("/auth/login", meSchema, b),
    // ---- two-step sign-in (Phase 20) ----
    mfa: {
      status: (o?: RequestOptions) => get("/auth/mfa", mfaStatusSchema, o),
      enroll: () =>
        post("/auth/mfa/enroll", z.object({ secret: z.string(), otpauth_uri: z.string() })),
      confirm: (code: string) =>
        post(
          "/auth/mfa/enroll/confirm",
          z.object({ recovery_codes: z.array(z.string()), status: mfaStatusSchema }),
          { code },
        ),
      disable: (code: string) => post("/auth/mfa/disable", mfaStatusSchema, { code }),
      recoveryCodes: (code: string) =>
        post("/auth/mfa/recovery-codes", z.object({ recovery_codes: z.array(z.string()) }), {
          code,
        }),
      stepUp: (code: string) => post("/auth/mfa/step-up", mfaStatusSchema, { code }),
      verify: (challenge: string, code: string) =>
        post("/auth/mfa/verify", meSchema, { challenge, code }),
    },
    logout: () => post("/auth/logout", noContent),
    me: (o?: RequestOptions) => get("/auth/me", meSchema, o),
    // ---- customizable shell: per-user layout ----
    uiPreferences: {
      get: (o?: RequestOptions) => get("/me/ui-preferences", uiPreferencesResponseSchema, o),
      save: (prefs: UiPreferences) =>
        request("PUT", "/me/ui-preferences", uiPreferencesResponseSchema, { body: prefs }),
      reset: () => request("DELETE", "/me/ui-preferences", noContent),
    },
    requestPasswordReset: (email: string) =>
      post("/auth/password-reset/request", acceptedSchema, { email }),
    completePasswordReset: (token: string, newPassword: string) =>
      post("/auth/password-reset/complete", statusSchema, { token, new_password: newPassword }),
    changePassword: (currentPassword: string, newPassword: string) =>
      post("/auth/password/change", meSchema, {
        current_password: currentPassword,
        new_password: newPassword,
      }),
    sessions: (o?: RequestOptions) => get("/auth/sessions", sessionListSchema, o),
    revokeSession: (id: string) =>
      request("DELETE", `/auth/sessions/${encodeURIComponent(id)}`, noContent),
    revokeOtherSessions: () => post("/auth/sessions/revoke-all", revokeAllSchema),
    activity: (o?: RequestOptions) => get("/auth/activity", securityEventListSchema, o),
    securityEvents: (params: { before?: string; eventType?: string } = {}, o?: RequestOptions) => {
      const q = new URLSearchParams({ limit: "50" });
      if (params.before) q.set("before", params.before);
      if (params.eventType) q.set("event_type", params.eventType);
      return get(`/security/events?${q.toString()}`, securityEventListSchema, o);
    },

    // ---- workspaces (Phase 3) ----
    tenants: (o?: RequestOptions) => get("/tenants", tenantListSchema, o),
    createTenant: (b: {
      name: string;
      slug?: string;
      timezone?: string;
      locale?: string;
      business_type?: string;
    }) => post("/tenants", tenantDetailSchema, b),
    slugCheck: (params: { slug?: string; name?: string }, o?: RequestOptions) => {
      const q = new URLSearchParams();
      if (params.slug !== undefined) q.set("slug", params.slug);
      if (params.name !== undefined) q.set("name", params.name);
      return get(`/tenants/slug-check?${q.toString()}`, slugCheckSchema, o);
    },
    switchTenant: (tenantId: string) =>
      post("/tenants/active", tenantDetailSchema, { tenant_id: tenantId }),
    tenant: (id: string, o?: RequestOptions) => get(`/tenants/${t(id)}`, tenantDetailSchema, o),
    updateTenant: (
      id: string,
      b: Partial<{
        name: string;
        slug: string;
        timezone: string;
        locale: string;
        business_type: string | null;
      }>,
    ) => request("PATCH", `/tenants/${t(id)}`, tenantDetailSchema, { body: b }),
    archiveTenant: (id: string, confirmSlug: string) =>
      post(`/tenants/${t(id)}/archive`, noContent, { confirm_slug: confirmSlug }),
    members: (id: string, o?: RequestOptions) =>
      get(`/tenants/${t(id)}/members`, memberListSchema, o),
    updateMember: (id: string, memberId: string, b: { role?: string; status?: string }) =>
      request("PATCH", `/tenants/${t(id)}/members/${t(memberId)}`, memberListSchema, { body: b }),
    removeMember: (id: string, memberId: string) =>
      request("DELETE", `/tenants/${t(id)}/members/${t(memberId)}`, noContent),
    leaveTenant: (id: string) => post(`/tenants/${t(id)}/leave`, noContent),
    transferOwnership: (id: string, membershipId: string) =>
      post(`/tenants/${t(id)}/transfer-ownership`, memberListSchema, {
        membership_id: membershipId,
      }),
    tenantRoles: (id: string, o?: RequestOptions) =>
      get(`/tenants/${t(id)}/roles`, tenantRoleListSchema, o),
    invitations: (id: string, o?: RequestOptions) =>
      get(`/tenants/${t(id)}/invitations`, invitationListSchema, o),
    invite: (id: string, b: { email: string; role: string }) =>
      post(`/tenants/${t(id)}/invitations`, invitationListSchema, b),
    revokeInvitation: (id: string, invitationId: string) =>
      request("DELETE", `/tenants/${t(id)}/invitations/${t(invitationId)}`, noContent),
    previewInvitation: (token: string) =>
      post("/invitations/preview", invitationPreviewSchema, { token }),
    acceptInvitation: (token: string) => post("/invitations/accept", tenantDetailSchema, { token }),
    tenantAudit: (id: string, before?: string, o?: RequestOptions) => {
      const q = new URLSearchParams({ limit: "50" });
      if (before) q.set("before", before);
      return get(`/tenants/${t(id)}/audit-events?${q.toString()}`, tenantAuditListSchema, o);
    },

    // ---- Control Center (Phase 4) ----
    dashboard: {
      overview: (id: string, range: DashboardRange, o?: RequestOptions) =>
        get(`/tenants/${t(id)}/dashboard/overview?range=${range}`, overviewSchema, o),
      chart: (
        id: string,
        range: DashboardRange,
        series: "workspace_activity" | "calls",
        o?: RequestOptions,
      ) => get(`/tenants/${t(id)}/dashboard/chart?range=${range}&series=${series}`, chartSchema, o),
      systemHealth: (id: string, o?: RequestOptions) =>
        get(`/tenants/${t(id)}/dashboard/system-health`, systemHealthSchema, o),
      activity: (id: string, before?: string, o?: RequestOptions) => {
        const q = new URLSearchParams({ limit: "15" });
        if (before) q.set("before", before);
        return get(`/tenants/${t(id)}/dashboard/activity?${q.toString()}`, activityFeedSchema, o);
      },
      liveCalls: (id: string, o?: RequestOptions) =>
        get(`/tenants/${t(id)}/dashboard/live-calls`, liveCallsSchema, o),
      campaigns: (id: string, o?: RequestOptions) =>
        get(`/tenants/${t(id)}/dashboard/campaigns`, unavailableWidgetSchema, o),
    },

    // ---- CRM (Phase 5) ----
    crm: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/crm`;
      return {
        leads: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/leads?${query.toString()}`, leadListSchema, o),
        lead: (id: string, o?: RequestOptions) => get(`${base}/leads/${t(id)}`, leadSchema, o),
        create: (body: Record<string, unknown>, allowDuplicate = false) =>
          post(`${base}/leads${allowDuplicate ? "?allow_duplicate=true" : ""}`, leadSchema, body),
        update: (id: string, body: Record<string, unknown>, allowDuplicate = false) =>
          request(
            "PATCH",
            `${base}/leads/${t(id)}${allowDuplicate ? "?allow_duplicate=true" : ""}`,
            leadSchema,
            { body },
          ),
        archive: (id: string) => post(`${base}/leads/${t(id)}/archive`, leadSchema),
        restore: (id: string) => post(`${base}/leads/${t(id)}/restore`, leadSchema),
        remove: (id: string) => request("DELETE", `${base}/leads/${t(id)}`, noContent),
        setDnc: (id: string, doNotContact: boolean, reason: string) =>
          post(`${base}/leads/${t(id)}/dnc`, leadSchema, { do_not_contact: doNotContact, reason }),
        setConsent: (id: string, body: { status: string; source?: string; scope?: string }) =>
          post(`${base}/leads/${t(id)}/consent`, leadSchema, body),
        setTags: (id: string, tagIds: string[]) =>
          request("PUT", `${base}/leads/${t(id)}/tags`, leadSchema, { body: { tag_ids: tagIds } }),
        notes: (id: string, o?: RequestOptions) =>
          get(`${base}/leads/${t(id)}/notes`, z.array(noteSchema), o),
        addNote: (id: string, body: string) =>
          post(`${base}/leads/${t(id)}/notes`, noteSchema, { body }),
        deleteNote: (id: string, noteId: string) =>
          request("DELETE", `${base}/leads/${t(id)}/notes/${t(noteId)}`, noContent),
        activity: (id: string, before?: string, o?: RequestOptions) =>
          get(
            `${base}/leads/${t(id)}/activity${before ? `?before=${encodeURIComponent(before)}` : ""}`,
            leadActivitySchema,
            o,
          ),
        bulk: (body: Record<string, unknown>) => post(`${base}/leads/bulk`, bulkResultSchema, body),
        exportCsv: (body: Record<string, unknown>) =>
          request("POST", `${base}/leads/export`, z.custom<Response>(), {
            body,
            raw: true,
            timeoutMs: 60_000,
          }),
        overview: (o?: RequestOptions) => get(`${base}/overview`, crmOverviewSchema, o),
        assignees: (o?: RequestOptions) => get(`${base}/assignees`, z.array(assigneeSchema), o),
        tags: (o?: RequestOptions) => get(`${base}/tags`, z.array(tagWithUsageSchema), o),
        createTag: (name: string, colorKey: string) =>
          post(`${base}/tags`, tagSchema, { name, color_key: colorKey }),
        updateTag: (id: string, body: { name?: string; color_key?: string }) =>
          request("PATCH", `${base}/tags/${t(id)}`, tagSchema, { body }),
        deleteTag: (id: string) =>
          request("DELETE", `${base}/tags/${t(id)}`, z.object({ leads_affected: z.number() })),
        fields: (o?: RequestOptions) => get(`${base}/custom-fields`, z.array(customFieldSchema), o),
        createField: (body: Record<string, unknown>) =>
          post(`${base}/custom-fields`, customFieldSchema, body),
        updateField: (id: string, body: Record<string, unknown>) =>
          request("PATCH", `${base}/custom-fields/${t(id)}`, customFieldSchema, { body }),
        deleteField: (id: string, confirm: boolean) =>
          request(
            "DELETE",
            `${base}/custom-fields/${t(id)}${confirm ? "?confirm=true" : ""}`,
            z.object({ values_deleted: z.number() }),
          ),
        imports: (o?: RequestOptions) =>
          get(`${base}/imports`, z.object({ imports: z.array(importJobSchema) }), o),
        importJob: (id: string, o?: RequestOptions) =>
          get(`${base}/imports/${t(id)}`, importJobSchema, o),
        upload: (file: File) => {
          const form = new FormData();
          form.append("file", file);
          return request("POST", `${base}/imports`, importJobSchema, {
            body: form,
            timeoutMs: 60_000,
          });
        },
        preview: (id: string, mapping: Record<string, string>) =>
          post(
            `${base}/imports/${t(id)}/preview`,
            importPreviewSchema,
            { mapping },
            { timeoutMs: 60_000 },
          ),
        run: (id: string, mapping: Record<string, string>, policy: string) =>
          post(`${base}/imports/${t(id)}/run`, importJobSchema, {
            mapping,
            duplicate_policy: policy,
          }),
        importErrors: (id: string, o?: RequestOptions) =>
          get(`${base}/imports/${t(id)}/errors`, z.array(importErrorSchema), o),
        importErrorsCsvUrl: (id: string) => `${root}${base}/imports/${t(id)}/errors.csv`,
      };
    },
    // ---- Telephony (Phase 6) ----
    telephony: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/telephony`;
      const p = (id: string) => `${base}/providers/${t(id)}`;
      return {
        providerTypes: (o?: RequestOptions) =>
          get(`${base}/provider-types`, z.array(providerTypeSchema), o),
        providers: (o?: RequestOptions) => get(`${base}/providers`, z.array(providerSchema), o),
        provider: (id: string, o?: RequestOptions) => get(p(id), providerSchema, o),
        createProvider: (body: {
          provider_key: string;
          display_name: string;
          environment: string;
          config: Record<string, string>;
        }) => post(`${base}/providers`, providerSchema, body),
        updateProvider: (id: string, body: { display_name?: string; environment?: string }) =>
          request("PATCH", p(id), providerSchema, { body }),
        // Provider round-trips can take a while; allow more than the default timeout.
        testProvider: (id: string) =>
          post(`${p(id)}/test`, providerSchema, undefined, { timeoutMs: 45_000 }),
        activate: (id: string) => post(`${p(id)}/activate`, providerSchema),
        disable: (id: string) => post(`${p(id)}/disable`, providerSchema),
        rotate: (id: string, config: Record<string, string>) =>
          post(`${p(id)}/rotate-credentials`, providerSchema, { config }),
        removeProvider: (id: string) => request("DELETE", p(id), noContent),
        diagnostics: (id: string, o?: RequestOptions) =>
          get(`${p(id)}/diagnostics`, diagnosticsSchema, o),
        events: (id: string, o?: RequestOptions) =>
          get(`${p(id)}/events`, z.array(webhookEventSchema), o),
        audit: (id: string, o?: RequestOptions) =>
          get(`${p(id)}/audit`, z.array(telephonyAuditEventSchema), o),
        replay: (eventId: string) =>
          post(`${base}/webhook-events/${t(eventId)}/replay`, z.object({ status: z.string() })),
        numbers: (o?: RequestOptions) => get(`${base}/numbers`, z.array(numberSchema), o),
        syncNumbers: (id: string) =>
          post(`${p(id)}/numbers/sync`, z.record(z.string(), z.number()), undefined, {
            timeoutMs: 45_000,
          }),
        updateNumber: (
          id: string,
          body: { display_label?: string | null; purpose?: string | null; enabled?: boolean },
        ) => request("PATCH", `${base}/numbers/${t(id)}`, numberSchema, { body }),
        calls: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/calls?${query.toString()}`, callListSchema, o),
        call: (id: string, o?: RequestOptions) =>
          get(`${base}/calls/${t(id)}`, callDetailSchema, o),
        placeCall: (body: {
          provider_id: string;
          from_number_id: string;
          to?: string;
          lead_id?: string;
          idempotency_key: string;
        }) => post(`${base}/calls`, callSchema, body, { timeoutMs: 45_000 }),
        hangup: (id: string) => post(`${base}/calls/${t(id)}/hangup`, callSchema),
        reconcile: (id: string) =>
          post(`${base}/calls/${t(id)}/reconcile`, callSchema, undefined, { timeoutMs: 45_000 }),
        enableSoftphone: (id: string) =>
          post(`${p(id)}/softphone/enable`, providerSchema, undefined, { timeoutMs: 45_000 }),
        disableSoftphone: (id: string) =>
          post(`${p(id)}/softphone/disable`, providerSchema, undefined, { timeoutMs: 45_000 }),
      };
    },
    // ---- Dialer (Phase 7) ----
    dialer: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/dialer`;
      const c = (id: string) => `${base}/calls/${t(id)}`;
      return {
        config: (o?: RequestOptions) => get(`${base}/config`, dialerConfigSchema, o),
        saveSettings: (body: {
          bridge_phone?: string | null;
          preferred_channel?: DialerChannel | null;
          default_provider_id?: string | null;
          default_number_id?: string | null;
        }) => request("PUT", `${base}/settings`, dialerConfigSchema, { body }),
        validate: (destination: string, region?: string | null, o?: RequestOptions) =>
          post(
            `${base}/validate-destination`,
            destinationCheckSchema,
            { destination, ...(region ? { region } : {}) },
            o,
          ),
        contacts: (q: string, o?: RequestOptions) =>
          get(
            `${base}/contacts?${new URLSearchParams({ q, limit: "8" }).toString()}`,
            z.array(dialerContactSchema),
            o,
          ),
        contact: (id: string, o?: RequestOptions) =>
          get(`${base}/contacts/${t(id)}`, contactContextSchema, o),
        placeCall: (body: {
          channel: DialerChannel;
          provider_id: string;
          from_number_id: string;
          to?: string;
          lead_id?: string;
          idempotency_key: string;
        }) => post(`${base}/calls`, dialerCallDetailSchema, body, { timeoutMs: 45_000 }),
        activeCall: (o?: RequestOptions) =>
          get(`${base}/active-call`, dialerCallDetailSchema.nullable(), o),
        calls: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/calls?${query.toString()}`, dialerCallListSchema, o),
        call: (id: string, o?: RequestOptions) => get(c(id), dialerCallDetailSchema, o),
        hangup: (id: string) => post(`${c(id)}/hangup`, dialerCallDetailSchema),
        reconcile: (id: string) =>
          post(`${c(id)}/reconcile`, dialerCallDetailSchema, undefined, { timeoutMs: 45_000 }),
        setLead: (id: string, leadId: string | null) =>
          request("PATCH", `${c(id)}/lead`, dialerCallDetailSchema, { body: { lead_id: leadId } }),
        addNote: (id: string, body: string) => post(`${c(id)}/notes`, callNoteSchema, { body }),
        editNote: (id: string, noteId: string, body: string) =>
          request("PATCH", `${c(id)}/notes/${t(noteId)}`, callNoteSchema, { body: { body } }),
        setDisposition: (id: string, code: string, note?: string | null) =>
          request("PUT", `${c(id)}/disposition`, dispositionSchema, { body: { code, note } }),
        addFollowUp: (
          id: string,
          body: { follow_up_at: string; timezone: string; note?: string },
        ) => post(`${c(id)}/follow-ups`, followUpSchema, body),
        updateFollowUp: (
          id: string,
          followUpId: string,
          body: { status?: string; follow_up_at?: string; timezone?: string; note?: string },
        ) => request("PATCH", `${c(id)}/follow-ups/${t(followUpId)}`, followUpSchema, { body }),
        favorites: (o?: RequestOptions) => get(`${base}/favorites`, z.array(favoriteSchema), o),
        addFavorite: (body: { display_name?: string; destination?: string; lead_id?: string }) =>
          post(`${base}/favorites`, favoriteSchema, body),
        updateFavorite: (id: string, body: { display_name?: string; sort_order?: number }) =>
          request("PATCH", `${base}/favorites/${t(id)}`, favoriteSchema, { body }),
        removeFavorite: (id: string) => request("DELETE", `${base}/favorites/${t(id)}`, noContent),
        softphoneToken: (providerId: string) =>
          post(
            `${base}/softphone/token?provider_id=${encodeURIComponent(providerId)}`,
            softphoneTokenSchema,
          ),
      };
    },
    agents: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/agents`;
      const one = (id: string) => `${base}/${t(id)}`;
      return {
        catalog: (o?: RequestOptions) => get(`${base}/catalog`, agentCatalogSchema, o),
        list: (status: string | null, o?: RequestOptions) =>
          get(status ? `${base}?status=${status}` : base, z.array(agentSchema), o),
        get: (id: string, o?: RequestOptions) => get(one(id), agentDetailSchema, o),
        create: (body: { name: string; description?: string }) =>
          post(base, agentDetailSchema, body),
        update: (id: string, body: { name?: string; description?: string }) =>
          request("PATCH", one(id), agentDetailSchema, { body }),
        duplicate: (id: string, name: string) =>
          post(`${one(id)}/duplicate`, agentDetailSchema, { name }),
        save: (id: string, revision: number, configuration: Record<string, unknown>) =>
          request("PUT", `${one(id)}/configuration`, agentDetailSchema, {
            body: { revision, configuration },
          }),
        validate: (id: string) => post(`${one(id)}/validate`, agentDetailSchema),
        preview: (
          id: string,
          message: string,
          history: { role: "caller" | "agent"; text: string }[],
        ) =>
          post(
            `${one(id)}/preview`,
            agentPreviewSchema,
            { message, history },
            { timeoutMs: 45_000 },
          ),
        publish: (id: string, revision: number, acknowledgeWarnings: boolean) =>
          post(`${one(id)}/publish`, agentVersionDetailSchema, {
            revision,
            acknowledge_warnings: acknowledgeWarnings,
          }),
        rollback: (id: string, versionId: string) =>
          post(`${one(id)}/rollback`, agentVersionDetailSchema, { version_id: versionId }),
        versions: (id: string, o?: RequestOptions) =>
          get(`${one(id)}/versions`, z.array(agentVersionSchema), o),
        version: (id: string, versionId: string, o?: RequestOptions) =>
          get(`${one(id)}/versions/${t(versionId)}`, agentVersionDetailSchema, o),
        diff: (id: string, from: string | null, to: string | null, o?: RequestOptions) => {
          const q = new URLSearchParams();
          if (from) q.set("from", from);
          if (to) q.set("to", to);
          return get(`${one(id)}/diff?${q.toString()}`, agentDiffSchema, o);
        },
        disable: (id: string) => post(`${one(id)}/disable`, agentDetailSchema),
        enable: (id: string) => post(`${one(id)}/enable`, agentDetailSchema),
        archive: (id: string) => post(`${one(id)}/archive`, agentDetailSchema),
        remove: (id: string) => request("DELETE", one(id), noContent),
      };
    },
    voiceStudio: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/voice-studio`;
      const one = (id: string) => `${base}/profiles/${t(id)}`;
      return {
        overview: (o?: RequestOptions) => get(`${base}/overview`, voiceStudioOverviewSchema, o),
        providers: (o?: RequestOptions) =>
          get(`${base}/providers`, z.array(voiceProviderSchema), o),
        updateProvider: (
          key: string,
          body: { enabled: boolean; allowed_models: string[]; default_model: string | null },
        ) => request("PUT", `${base}/providers/${t(key)}/settings`, voiceProviderSchema, { body }),
        catalog: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/catalog?${query.toString()}`, voiceCatalogSchema, {
            timeoutMs: 30_000,
            ...o,
          }),
        voice: (voiceId: string, o?: RequestOptions) =>
          get(`${base}/catalog/${t(voiceId)}`, catalogVoiceSchema, o),
        refreshCatalog: () =>
          post(
            `${base}/catalog/refresh`,
            z.object({
              ok: z.boolean(),
              voice_count: z.number(),
              error_code: z.string().nullable(),
              message: z.string().nullable(),
            }),
            undefined,
            { timeoutMs: 30_000 },
          ),
        favorite: (voiceId: string, on: boolean) =>
          request(on ? "PUT" : "DELETE", `${base}/catalog/${t(voiceId)}/favorite`, noContent),
        /** Provider sample clip (raw Response; the caller reads the blob). */
        sample: (voiceId: string, o?: RequestOptions) =>
          request<Response>("GET", `${base}/catalog/${t(voiceId)}/sample`, z.any(), {
            ...o,
            raw: true,
            timeoutMs: 20_000,
          }),
        /** Generated preview audio (raw Response). Abort `signal` to cancel. */
        preview: (body: Record<string, unknown>, o?: RequestOptions) =>
          request<Response>("POST", `${base}/preview`, z.any(), {
            ...o,
            body,
            raw: true,
            timeoutMs: 30_000,
          }),
        usage: (o?: RequestOptions) => get(`${base}/preview/usage`, previewUsageSchema, o),
        jobs: (o?: RequestOptions) => get(`${base}/preview/jobs`, z.array(previewJobSchema), o),
        bindable: (o?: RequestOptions) => get(`${base}/bindable`, z.array(bindableVoiceSchema), o),
        list: (status: string | null, o?: RequestOptions) =>
          get(
            status ? `${base}/profiles?status=${status}` : `${base}/profiles`,
            z.array(voiceProfileSchema),
            o,
          ),
        get: (id: string, o?: RequestOptions) => get(one(id), voiceProfileDetailSchema, o),
        create: (body: { name: string; description?: string }) =>
          post(`${base}/profiles`, voiceProfileDetailSchema, body),
        update: (id: string, body: { name?: string; description?: string }) =>
          request("PATCH", one(id), voiceProfileDetailSchema, { body }),
        duplicate: (id: string, name: string) =>
          post(`${one(id)}/duplicate`, voiceProfileDetailSchema, { name }),
        save: (id: string, revision: number, configuration: Record<string, unknown>) =>
          request("PUT", `${one(id)}/configuration`, voiceProfileDetailSchema, {
            body: { revision, configuration },
          }),
        validate: (id: string) => post(`${one(id)}/validate`, voiceProfileDetailSchema),
        publish: (id: string, revision: number, acknowledgeWarnings: boolean) =>
          post(`${one(id)}/publish`, voiceProfileVersionDetailSchema, {
            revision,
            acknowledge_warnings: acknowledgeWarnings,
          }),
        rollback: (id: string, versionId: string) =>
          post(`${one(id)}/rollback`, voiceProfileVersionDetailSchema, { version_id: versionId }),
        versions: (id: string, o?: RequestOptions) =>
          get(`${one(id)}/versions`, z.array(voiceProfileVersionSchema), o),
        version: (id: string, versionId: string, o?: RequestOptions) =>
          get(`${one(id)}/versions/${t(versionId)}`, voiceProfileVersionDetailSchema, o),
        diff: (id: string, from: string | null, to: string | null, o?: RequestOptions) => {
          const q = new URLSearchParams();
          if (from) q.set("from", from);
          if (to) q.set("to", to);
          return get(`${one(id)}/diff?${q.toString()}`, agentDiffSchema, o);
        },
        disable: (id: string) => post(`${one(id)}/disable`, voiceProfileDetailSchema),
        enable: (id: string) => post(`${one(id)}/enable`, voiceProfileDetailSchema),
        archive: (id: string) => post(`${one(id)}/archive`, voiceProfileDetailSchema),
        remove: (id: string) => request("DELETE", one(id), noContent),
      };
    },
    campaigns: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/campaigns`;
      const one = (id: string) => `${base}/${t(id)}`;
      const tpl = `/tenants/${t(tenantId)}/campaign-templates`;
      return {
        overview: (o?: RequestOptions) => get(`${base}/overview`, campaignOverviewSchema, o),
        list: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}?${query.toString()}`, z.array(campaignRowSchema), o),
        catalog: (o?: RequestOptions) =>
          get(
            `${base}/catalog`,
            z
              .object({ types: z.array(z.string()), dispositions: z.array(z.string()) })
              .passthrough(),
            o,
          ),
        get: (id: string, o?: RequestOptions) => get(one(id), campaignDetailSchema, o),
        create: (body: Record<string, unknown>) => post(base, campaignDetailSchema, body),
        update: (id: string, body: Record<string, unknown>) =>
          request("PATCH", one(id), campaignDetailSchema, { body }),
        duplicate: (id: string, name: string) =>
          post(`${one(id)}/duplicate`, campaignDetailSchema, { name }),
        validate: (id: string) =>
          post(`${one(id)}/validate`, campaignDetailSchema, undefined, { timeoutMs: 30_000 }),
        act: (
          id: string,
          action: string,
          body: { comment?: string; acknowledge_warnings?: boolean } = {},
        ) => post(`${one(id)}/${action}`, campaignDetailSchema, body),
        snapshot: (id: string, confirmInvalidate: boolean) =>
          post(
            `${one(id)}/audience/snapshot`,
            campaignDetailSchema,
            { confirm_invalidate: confirmInvalidate },
            { timeoutMs: 60_000 },
          ),
        importAudience: (id: string, file: File, confirmInvalidate: boolean) => {
          const form = new FormData();
          form.append("file", file);
          return request(
            "POST",
            `${one(id)}/audience/import?confirm_invalidate=${confirmInvalidate}`,
            campaignDetailSchema,
            {
              body: form,
              timeoutMs: 60_000,
            },
          );
        },
        audience: (id: string, eligibility: string | null, offset: number, o?: RequestOptions) =>
          get(
            `${one(id)}/audience?limit=50&offset=${offset}${eligibility ? `&eligibility=${eligibility}` : ""}`,
            audiencePageSchema,
            o,
          ),
        audienceReport: (id: string) =>
          request<Response>("GET", `${one(id)}/audience/report`, z.any(), {
            raw: true,
            timeoutMs: 30_000,
          }),
        activity: (id: string, o?: RequestOptions) =>
          get(`${one(id)}/activity`, z.array(campaignActivitySchema), o),
        approvals: (id: string, o?: RequestOptions) =>
          get(`${one(id)}/approvals`, z.array(campaignApprovalSchema), o),
        schedulePreview: (id: string, o?: RequestOptions) =>
          get(`${one(id)}/schedule/preview`, schedulePreviewSchema, o),
        executionStatus: (id: string, o?: RequestOptions) =>
          get(`${one(id)}/execution-status`, executionStatusSchema, o),
        policy: (o?: RequestOptions) =>
          get(`/tenants/${t(tenantId)}/campaign-settings`, campaignPolicySchema, o),
        savePolicy: (body: Record<string, unknown>) =>
          request("PUT", `/tenants/${t(tenantId)}/campaign-settings`, campaignPolicySchema, {
            body,
          }),
        templates: (o?: RequestOptions) => get(tpl, z.array(campaignTemplateSchema), o),
        createTemplate: (body: Record<string, unknown>) => post(tpl, campaignTemplateSchema, body),
        archiveTemplate: (id: string) => post(`${tpl}/${t(id)}/archive`, campaignTemplateSchema),
        applyTemplate: (id: string, name: string) =>
          post(`${tpl}/${t(id)}/apply`, campaignDetailSchema, { name }),
      };
    },
    myVoice: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/voice-studio/my-voice`;
      const one = (id: string) => `${base}/${t(id)}`;
      const upload = (
        path: string,
        wav: Blob,
        method: "POST" | "PUT",
        extra: Record<string, string> = {},
      ) => {
        const form = new FormData();
        form.append("audio", wav, "take.wav");
        for (const [k, val] of Object.entries(extra)) form.append(k, val);
        return { form, path, method };
      };
      return {
        list: (o?: RequestOptions) =>
          get(
            base,
            z
              .object({ items: z.array(voiceCloneProjectSchema), script_lines: z.number() })
              .passthrough(),
            o,
          ),
        create: (name: string) => post(base, voiceCloneProjectSchema, { name, language: "hi" }),
        get: (id: string, o?: RequestOptions) => get(one(id), voiceCloneProjectSchema, o),
        statement: (id: string, name: string, o?: RequestOptions) =>
          get(
            `${one(id)}/consent-statement?name=${encodeURIComponent(name)}`,
            z.object({ statement: z.string(), code: z.string() }),
            o,
          ),
        consent: (
          id: string,
          wav: Blob,
          speakerName: string,
          attestation: Record<string, boolean>,
        ) => {
          const u = upload(`${one(id)}/consent`, wav, "POST", {
            speaker_name: speakerName,
            attestation: JSON.stringify(attestation),
          });
          return request(u.method, u.path, voiceCloneProjectSchema, {
            body: u.form,
            timeoutMs: 60_000,
          });
        },
        saveLine: (id: string, lineId: string, wav: Blob) => {
          const u = upload(`${one(id)}/lines/${t(lineId)}`, wav, "PUT");
          return request(
            u.method,
            u.path,
            z.object({ recording: voiceCloneRecordingSchema, progress: voiceCloneProgressSchema }),
            {
              body: u.form,
              timeoutMs: 60_000,
            },
          );
        },
        lineAudio: (id: string, lineId: string, o?: RequestOptions) =>
          request<Response>("GET", `${one(id)}/lines/${t(lineId)}/audio`, z.any(), {
            raw: true,
            ...o,
          }),
        deleteLine: (id: string, lineId: string) =>
          request("DELETE", `${one(id)}/lines/${t(lineId)}`, noContent),
        dataset: (id: string) =>
          request<Response>("GET", `${one(id)}/dataset`, z.any(), {
            raw: true,
            timeoutMs: 120_000,
          }),
        revoke: (id: string, reason: string | null) =>
          post(`${one(id)}/revoke`, voiceCloneProjectSchema, { reason }),
        uploadModel: (id: string, file: File) => {
          const form = new FormData();
          form.append("model", file, file.name);
          return request("POST", `${one(id)}/model`, voiceCloneProjectSchema, {
            body: form,
            timeoutMs: 300_000,
          });
        },
      };
    },
    analytics: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/analytics`;
      return {
        catalog: (o?: RequestOptions) => get(`${base}/catalog`, anCatalogSchema, o),
        dashboard: (days: number, o?: RequestOptions) =>
          get(`${base}/dashboard?days=${days}`, anDashboardSchema, o),
        query: (definition: Record<string, unknown>, compare = false) =>
          post(`${base}/query`, anResultSchema, { definition, compare }),
        reports: (o?: RequestOptions) =>
          get(`${base}/reports`, z.object({ items: z.array(anReportSchema) }), o),
        saveReport: (id: string | null, body: Record<string, unknown>) =>
          id
            ? request("PUT", `${base}/reports/${t(id)}`, anReportSchema, { body })
            : post(`${base}/reports`, anReportSchema, body),
        runReport: (id: string, o?: RequestOptions) =>
          get(
            `${base}/reports/${t(id)}/run`,
            z.object({ report: anReportSchema, result: anResultSchema }),
            o,
          ),
        archiveReport: (id: string) => request("DELETE", `${base}/reports/${t(id)}`, noContent),
        export: (definition: Record<string, unknown>, format: "csv" | "json") =>
          post(
            `${base}/exports`,
            z.object({ id: z.string(), rows: z.number(), expires_at: z.string(), url: z.string() }),
            { definition, format },
          ),
        schedule: (id: string, body: Record<string, unknown>) =>
          post(`${base}/reports/${t(id)}/schedules`, z.record(z.string(), z.unknown()), body),
        dataQuality: (o?: RequestOptions) => get(`${base}/data-quality`, anDqSchema, o),
        runDataQuality: () => post(`${base}/data-quality/run`, anDqSchema),
      };
    },
    billing: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/billing`;
      return {
        overview: (o?: RequestOptions) => get(base, billOverviewSchema, o),
        plans: (o?: RequestOptions) => get(`${base}/plans`, billPlansSchema, o),
        usage: (meter: string, o?: RequestOptions) =>
          get(`${base}/usage/${t(meter)}`, billUsageDetailSchema, o),
        preview: (plan_code: string) => post(`${base}/preview`, billPreviewSchema, { plan_code }),
        change: (plan_code: string, subscription_version: number) =>
          post(
            `${base}/change`,
            z.object({
              kind: z.string(),
              invoice: billInvoiceSchema.nullable(),
              overview: billOverviewSchema,
            }),
            { plan_code, subscription_version },
          ),
        cancelChange: () => post(`${base}/change/cancel`, billOverviewSchema),
        cancel: (reason: string | null) => post(`${base}/cancel`, billOverviewSchema, { reason }),
        resume: () => post(`${base}/resume`, billOverviewSchema),
        addon: (code: string, quantity: number) =>
          post(`${base}/addons`, billOverviewSchema, { code, quantity }),
        profile: (body: Record<string, unknown>) =>
          request("PATCH", `${base}/profile`, billProfileSchema, { body }),
        invoices: (o?: RequestOptions) => get(`${base}/invoices`, z.array(billInvoiceSchema), o),
        invoice: (id: string, o?: RequestOptions) =>
          get(`${base}/invoices/${t(id)}`, billInvoiceDetailSchema, o),
        checkout: (id: string) =>
          post(`${base}/invoices/${t(id)}/checkout`, z.object({ url: z.string() })),
      };
    },
    ops: () => {
      const base = "/platform/ops";
      const any = z.record(z.string(), z.unknown());
      return {
        health: (o?: RequestOptions) => get(`${base}/health`, opsHealthSchema, o),
        findings: (o?: RequestOptions) => get(`${base}/findings`, z.array(opsFindingSchema), o),
        createFinding: (b: Record<string, unknown>) =>
          post(`${base}/findings`, opsFindingSchema, b),
        updateFinding: (id: string, b: Record<string, unknown>) =>
          request("PATCH", `${base}/findings/${t(id)}`, opsFindingSchema, { body: b }),
        incidents: (o?: RequestOptions) => get(`${base}/incidents`, z.array(opsIncidentSchema), o),
        createIncident: (b: Record<string, unknown>) =>
          post(`${base}/incidents`, opsIncidentSchema, b),
        updateIncident: (id: string, b: Record<string, unknown>) =>
          request("PATCH", `${base}/incidents/${t(id)}`, opsIncidentSchema, { body: b }),
        backups: (o?: RequestOptions) => get(`${base}/backups`, opsBackupsSchema, o),
        releases: (o?: RequestOptions) => get(`${base}/releases`, z.array(opsReleaseSchema), o),
        createRelease: (b: Record<string, unknown>) =>
          post(`${base}/releases`, opsReleaseSchema, b),
        releaseStatus: (id: string, status: string) =>
          post(`${base}/releases/${t(id)}/status`, opsReleaseSchema, { status }),
        approve: (id: string, b: Record<string, unknown>) =>
          post(`${base}/releases/${t(id)}/approve`, opsReleaseSchema, b),
        checklist: (o?: RequestOptions) => get(`${base}/checklist`, z.array(opsChecklistSchema), o),
        updateChecklist: (key: string, status: string, evidence: string | null) =>
          request("PUT", `${base}/checklist/${t(key)}`, any, { body: { status, evidence } }),
        audit: (q: string, o?: RequestOptions) =>
          get(`${base}/audit${q}`, z.array(opsAuditSchema), o),
        revokeTenantSessions: (tenantId: string, reason: string) =>
          post(
            `${base}/tenants/${t(tenantId)}/revoke-sessions`,
            z.object({ revoked: z.number() }),
            {
              reason,
            },
          ),
      };
    },
    privacy: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/privacy`;
      return {
        overview: (o?: RequestOptions) => get(base, privacyOverviewSchema, o),
        settings: (b: Record<string, unknown>) =>
          request("PATCH", `${base}/settings`, privacySettingsSchema, { body: b }),
        requests: (o?: RequestOptions) => get(`${base}/requests`, z.array(dataRequestSchema), o),
        createRequest: (b: Record<string, unknown>) =>
          post(`${base}/requests`, dataRequestSchema, b),
        decide: (id: string, approve: boolean) =>
          post(`${base}/requests/${t(id)}/decision`, dataRequestSchema, { approve }),
        exportUrl: (id: string) => `${base}/requests/${t(id)}/export`,
        downloadExport: (id: string) =>
          request<Response>("GET", `${base}/requests/${t(id)}/export`, z.any(), { raw: true }),
      };
    },
    platformBilling: () => {
      const base = "/platform/billing";
      const ten = (id: string) => `${base}/tenants/${t(id)}`;
      const any = z.record(z.string(), z.unknown());
      return {
        overview: (o?: RequestOptions) => get(base, billAdminOverviewSchema, o),
        tenant: (id: string, o?: RequestOptions) => get(ten(id), billAdminTenantSchema, o),
        recordPayment: (id: string, invoiceId: string, reference: string, reason: string) =>
          post(`${ten(id)}/invoices/${t(invoiceId)}/payments`, any, { reference, reason }),
        adjustment: (id: string, body: Record<string, unknown>) =>
          post(`${ten(id)}/adjustments`, any, body),
        decide: (id: string, adjId: string, approve: boolean) =>
          post(`${ten(id)}/adjustments/${t(adjId)}/decision`, any, { approve }),
        extendTrial: (id: string, days: number, reason: string) =>
          post(`${ten(id)}/trial`, any, { days, reason }),
        setPlan: (id: string, plan_code: string, reason: string) =>
          post(`${ten(id)}/plan`, any, { plan_code, reason }),
        override: (id: string, body: Record<string, unknown>) =>
          post(`${ten(id)}/overrides`, any, body),
        removeOverride: (id: string, overrideId: string) =>
          request("DELETE", `${ten(id)}/overrides/${t(overrideId)}`, noContent),
        retryEvent: (eventId: string) => post(`${base}/provider-events/${t(eventId)}/retry`, any),
      };
    },
    workflows: (tenantId: string) => {
      const ws = `/tenants/${t(tenantId)}`;
      const one = (id: string) => `${ws}/workflows/${t(id)}`;
      const put = <T>(path: string, schema: z.ZodType<T>, body: unknown) =>
        request("PUT", path, schema, { body });
      const idem = () => `ui-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      return {
        catalog: (o?: RequestOptions) => get(`${ws}/workflows/catalog`, wfCatalogSchema, o),
        list: (o?: RequestOptions) =>
          get(`${ws}/workflows`, z.object({ items: z.array(wfSummarySchema) }), o),
        create: (body: Record<string, unknown>) => post(`${ws}/workflows`, wfDetailSchema, body),
        get: (id: string, o?: RequestOptions) => get(one(id), wfDetailSchema, o),
        saveDraft: (id: string, body: Record<string, unknown>) =>
          put(`${one(id)}/draft`, wfDetailSchema, body),
        publish: (id: string, body: Record<string, unknown>) =>
          post(`${one(id)}/publish`, wfDetailSchema, body),
        state: (id: string, action: "pause" | "resume" | "archive") =>
          post(`${one(id)}/${action}`, wfDetailSchema),
        duplicate: (id: string) => post(`${one(id)}/duplicate`, wfDetailSchema),
        test: (id: string, payload: Record<string, unknown>) =>
          post(`${one(id)}/test`, z.record(z.string(), z.unknown()), { payload }),
        run: (id: string, payload: Record<string, unknown>, reason: string) =>
          post(`${one(id)}/run`, z.record(z.string(), z.unknown()), {
            payload,
            reason,
            idempotency_key: idem(),
          }),
        webhook: (id: string) =>
          post(
            `${one(id)}/webhook`,
            z.object({
              url_path: z.string(),
              secret: z.string(),
              signing: z.string(),
              note: z.string(),
            }),
          ),
        schedulePreview: (schedule: Record<string, unknown>) =>
          post(
            `${ws}/workflows/schedule-preview`,
            z.object({ errors: z.array(z.string()), next: z.array(z.string()) }),
            { schedule },
          ),
        executions: (q: string, o?: RequestOptions) =>
          get(
            `${ws}/workflow-executions?${q}`,
            z.object({ items: z.array(wfExecutionSchema), total: z.number() }),
            o,
          ),
        execution: (id: string, o?: RequestOptions) =>
          get(`${ws}/workflow-executions/${t(id)}`, wfExecutionSchema, o),
        metrics: (o?: RequestOptions) =>
          get(`${ws}/workflow-executions/metrics`, wfMetricsSchema, o),
        cancel: (id: string, reason: string) =>
          post(`${ws}/workflow-executions/${t(id)}/cancel`, wfExecutionSchema, { reason }),
        replay: (id: string, reason: string) =>
          post(`${ws}/workflow-executions/${t(id)}/replay`, wfExecutionSchema, { reason }),
        approvals: (status: string, o?: RequestOptions) =>
          get(
            `${ws}/workflow-approvals?status=${status}`,
            z.object({ items: z.array(wfApprovalSchema) }),
            o,
          ),
        decide: (id: string, approve: boolean, reason: string | null) =>
          post(
            `${ws}/workflow-approvals/${t(id)}/decide`,
            z.object({ id: z.string(), status: z.string() }),
            { approve, reason },
          ),
        endpoints: (o?: RequestOptions) =>
          get(
            `${ws}/workflow-endpoints`,
            z.object({
              items: z.array(
                z.object({
                  id: z.string(),
                  name: z.string(),
                  url: z.string(),
                  enabled: z.boolean(),
                  signed: z.boolean(),
                }),
              ),
            }),
            o,
          ),
        createEndpoint: (name: string, url: string) =>
          post(
            `${ws}/workflow-endpoints`,
            z
              .object({ id: z.string(), signing_secret: z.string(), note: z.string() })
              .passthrough(),
            { name, url },
          ),
        deleteEndpoint: (id: string) =>
          request("DELETE", `${ws}/workflow-endpoints/${t(id)}`, noContent),
        notifications: (o?: RequestOptions) => get(`${ws}/notifications`, notificationsSchema, o),
        markRead: (ids: string[] | null) => post(`${ws}/notifications/read`, noContent, { ids }),
      };
    },
    intelligence: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/intelligence`;
      const qs = (p: Record<string, unknown>) =>
        Object.entries(p)
          .filter(([, v]) => v !== undefined && v !== null && v !== "")
          .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`)
          .join("&");
      const put = <T>(path: string, schema: z.ZodType<T>, body: unknown) =>
        request("PUT", path, schema, { body });
      const patch = <T>(path: string, schema: z.ZodType<T>, body: unknown) =>
        request("PATCH", path, schema, { body });
      return {
        overview: (days: number, o?: RequestOptions) =>
          get(`${base}/overview?days=${days}`, intelOverviewSchema, o),
        calls: (filters: Record<string, unknown>, o?: RequestOptions) =>
          get(`${base}/calls?${qs(filters)}`, intelCallsSchema, o),
        exportUrl: (filters: Record<string, unknown>) =>
          `/api/v1${base}/calls/export.csv?${qs(filters)}`,
        call: (id: string, o?: RequestOptions) =>
          get(`${base}/calls/${t(id)}`, intelDetailSchema, o),
        transcript: (id: string, unredacted: boolean, o?: RequestOptions) =>
          get(
            `${base}/calls/${t(id)}/transcript?unredacted=${unredacted}`,
            intelTranscriptSchema,
            o,
          ),
        process: (id: string, reprocess: boolean, retranscribe = false) =>
          post(
            `${base}/calls/${t(id)}/${reprocess ? "reprocess" : "process"}`,
            z.object({ job: intelJobSchema, created: z.boolean() }),
            {
              idempotency_key: `ui-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
              retranscribe,
            },
          ),
        uploadTranscript: (id: string, text: string) =>
          post(
            `${base}/calls/${t(id)}/transcript`,
            z.object({ transcript_id: z.string() }).passthrough(),
            {
              text,
            },
          ),
        search: (q: string, phrase: boolean, o?: RequestOptions) =>
          get(`${base}/search?${qs({ q, phrase })}`, intelSearchSchema, o),
        categories: (o?: RequestOptions) =>
          get(`${base}/categories`, z.object({ items: z.array(intelCategorySchema) }), o),
        createCategory: (body: Record<string, unknown>) =>
          post(`${base}/categories`, intelCategorySchema, body),
        updateCategory: (id: string, body: Record<string, unknown>) =>
          patch(`${base}/categories/${t(id)}`, intelCategorySchema, body),
        deleteCategory: (id: string) => request("DELETE", `${base}/categories/${t(id)}`, noContent),
        scorecards: (o?: RequestOptions) =>
          get(`${base}/scorecards`, z.object({ items: z.array(intelScorecardSchema) }), o),
        saveScorecard: (id: string | null, body: Record<string, unknown>) =>
          id
            ? put(`${base}/scorecards/${t(id)}`, intelScorecardSchema, body)
            : post(`${base}/scorecards`, intelScorecardSchema, body),
        reviews: (status: string | null, o?: RequestOptions) =>
          get(
            `${base}/reviews?${qs({ status })}`,
            z.object({ items: z.array(intelReviewSchema), total: z.number() }),
            o,
          ),
        startReview: (callId: string, scorecardId: string) =>
          post(`${base}/calls/${t(callId)}/review`, intelReviewSchema, {
            scorecard_id: scorecardId,
          }),
        saveReview: (id: string, body: Record<string, unknown>, submit: boolean) =>
          submit
            ? post(`${base}/reviews/${t(id)}/submit`, intelReviewSchema, body)
            : patch(`${base}/reviews/${t(id)}`, intelReviewSchema, body),
        reopenReview: (id: string, reason: string) =>
          post(`${base}/reviews/${t(id)}/reopen`, intelReviewSchema, { reason }),
        feedback: (callId: string, body: Record<string, unknown>) =>
          post(
            `${base}/calls/${t(callId)}/feedback`,
            z.object({ id: z.string() }).passthrough(),
            body,
          ),
        coaching: (days: number, o?: RequestOptions) =>
          get(`${base}/coaching?days=${days}`, intelCoachingSchema, o),
        settings: (o?: RequestOptions) => get(`${base}/settings`, intelSettingsSchema, o),
        saveSettings: (body: Record<string, unknown>) =>
          put(`${base}/settings`, intelSettingsSchema, body),
      };
    },
    callCenter: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/call-center`;
      const put = <T>(path: string, schema: z.ZodType<T>, body: unknown) =>
        request("PUT", path, schema, { body });
      return {
        workspace: (o?: RequestOptions) => get(`${base}/workspace`, ccWorkspaceSchema, o),
        heartbeat: (sessionId: string) =>
          post(`${base}/presence/heartbeat`, ccPresenceSchema, { session_id: sessionId }),
        setPresence: (body: {
          session_id: string;
          status: string;
          reason?: string | null;
          version?: number;
        }) => put(`${base}/presence`, ccPresenceSchema, body),
        events: (cursor: number, o?: RequestOptions) =>
          get(`${base}/events?cursor=${cursor}`, ccEventsSchema, o),
        accept: (entryId: string) =>
          post(
            `${base}/offers/${t(entryId)}/accept`,
            z.object({ entry_id: z.string(), call_id: z.string(), status: z.string() }),
          ),
        decline: (entryId: string) => post(`${base}/offers/${t(entryId)}/decline`, noContent),
        softphoneToken: (providerId: string) =>
          post(
            `${base}/softphone/token?provider_id=${encodeURIComponent(providerId)}`,
            softphoneTokenSchema,
          ),
        callOut: (body: Record<string, unknown>) =>
          post(
            `${base}/calls`,
            z.object({ call_id: z.string(), status: z.string(), channel: z.string() }),
            body,
          ),
        hangup: (callId: string) =>
          post(
            `${base}/calls/${t(callId)}/hangup`,
            z.object({ call_id: z.string(), status: z.string() }),
          ),
        transfer: (callId: string, body: { target_type: string; target_ref: string }) =>
          post(
            `${base}/calls/${t(callId)}/transfer`,
            z.object({ id: z.string(), status: z.string(), target_type: z.string() }),
            body,
          ),
        wrapUp: (callId: string, body: Record<string, unknown>) =>
          post(
            `${base}/calls/${t(callId)}/wrap-up`,
            z.object({ call_id: z.string() }).passthrough(),
            body,
          ),
        assist: (callId: string, question: string) =>
          post(`${base}/calls/${t(callId)}/assist`, ccAssistSchema, { question }),
        history: (o?: RequestOptions) => get(`${base}/history`, ccHistorySchema, o),
        followUps: (o?: RequestOptions) => get(`${base}/follow-ups`, ccFollowUpsSchema, o),
        setFollowUp: (id: string, status: string) =>
          request("PATCH", `${base}/follow-ups/${t(id)}`, noContent, { body: { status } }),
        supervisor: (o?: RequestOptions) => get(`${base}/supervisor`, ccSupervisorSchema, o),
        override: (userId: string, status: string, reason: string) =>
          put(`${base}/agents/${t(userId)}/presence`, ccPresenceSchema, { status, reason }),
        pauseQueue: (id: string, paused: boolean) =>
          put(`${base}/queues/${t(id)}/paused`, ccQueueSchema, { paused }),
        settings: (o?: RequestOptions) => get(`${base}/settings`, ccSettingsSchema, o),
        saveSettings: (body: Record<string, unknown>) =>
          put(`${base}/settings`, ccSettingsSchema, body),
        teams: (o?: RequestOptions) =>
          get(`${base}/teams`, z.object({ items: z.array(ccTeamSchema) }), o),
        createTeam: (body: { name: string; description?: string | null }) =>
          post(`${base}/teams`, z.object({ id: z.string(), name: z.string() }), body),
        saveMember: (teamId: string, body: Record<string, unknown>) =>
          put(
            `${base}/teams/${t(teamId)}/members`,
            z.object({ id: z.string() }).passthrough(),
            body,
          ),
        removeMember: (teamId: string, memberId: string) =>
          request("DELETE", `${base}/teams/${t(teamId)}/members/${t(memberId)}`, noContent),
        queues: (o?: RequestOptions) =>
          get(`${base}/queues`, z.object({ items: z.array(ccQueueSchema) }), o),
        saveQueue: (id: string | null, body: Record<string, unknown>) => {
          const schema = z.object({ queue: ccQueueSchema, number_problems: z.array(z.string()) });
          return id
            ? put(`${base}/queues/${t(id)}`, schema, body)
            : post(`${base}/queues`, schema, body);
        },
        dispositions: (o?: RequestOptions) =>
          get(`${base}/dispositions`, z.object({ items: z.array(ccDispositionSchema) }), o),
        hold: (callId: string, on: boolean) =>
          post(`${base}/calls/${t(callId)}/hold`, z.object({ held: z.boolean() }), { on }),
        mute: (callId: string, on: boolean) =>
          post(`${base}/calls/${t(callId)}/mute`, z.object({ muted: z.boolean() }), { on }),
        consult: (
          callId: string,
          body: { action: string; target_type?: string; target_ref?: string },
        ) => post(`${base}/calls/${t(callId)}/consult`, z.object({ status: z.string() }), body),
        monitor: (callId: string, mode: string | null) =>
          put(
            `${base}/calls/${t(callId)}/monitor`,
            z.object({ mode: z.string().nullable() }).passthrough(),
            {
              mode,
            },
          ),
        recordings: (callId: string, o?: RequestOptions) =>
          get(
            `${base}/calls/${t(callId)}/recordings`,
            z.object({ items: z.array(ccRecordingSchema) }),
            o,
          ),
        recordingLink: (id: string, download: boolean) =>
          post(
            `${base}/recordings/${t(id)}/link?download=${download}`,
            z.object({ url: z.string(), expires_at: z.string() }),
          ),
      };
    },
    execution: (tenantId: string) => {
      const ws = `/tenants/${t(tenantId)}`;
      const ex = (cid: string) => `${ws}/campaigns/${t(cid)}/execution`;
      const runQ = (runId?: string | null) => (runId ? `run_id=${encodeURIComponent(runId)}&` : "");
      return {
        console: (cid: string, o?: RequestOptions) => get(ex(cid), execConsoleSchema, o),
        preview: (cid: string, body: Record<string, unknown>) =>
          post(`${ex(cid)}/preview`, execPreviewSchema, body),
        start: (cid: string, body: Record<string, unknown>) =>
          post(`${ex(cid)}/start`, z.object({ run: execRunSchema, created: z.boolean() }), body, {
            timeoutMs: 60_000,
          }),
        control: (cid: string, action: string, body: Record<string, unknown>) =>
          post(`${ex(cid)}/${action}`, z.object({ run: execRunSchema }), body),
        events: (cid: string, runId: string | null, level: string | null, o?: RequestOptions) =>
          get(
            `${ex(cid)}/events?${runQ(runId)}limit=100${level ? `&level=${level}` : ""}`,
            z.object({
              run_id: z.string(),
              items: z.array(execEventSchema),
              next_before: z.string().nullable(),
            }),
            o,
          ),
        jobs: (
          cid: string,
          runId: string | null,
          status: string | null,
          offset: number,
          o?: RequestOptions,
        ) =>
          get(
            `${ws}/campaigns/${t(cid)}/jobs?${runQ(runId)}limit=50&offset=${offset}${status ? `&status=${status}` : ""}`,
            z.object({ run_id: z.string(), items: z.array(execJobSchema), has_more: z.boolean() }),
            o,
          ),
        cancelJob: (cid: string, jobId: string) =>
          post(`${ws}/campaigns/${t(cid)}/jobs/${t(jobId)}/cancel`, execJobSchema, {}),
        attempts: (
          cid: string,
          runId: string | null,
          status: string | null,
          offset: number,
          o?: RequestOptions,
        ) =>
          get(
            `${ws}/campaigns/${t(cid)}/attempts?${runQ(runId)}limit=50&offset=${offset}${status ? `&status=${status}` : ""}`,
            z.object({
              run_id: z.string(),
              items: z.array(execAttemptSchema),
              has_more: z.boolean(),
            }),
            o,
          ),
        terminate: (attemptId: string) =>
          post(`${ws}/attempts/${t(attemptId)}/terminate`, execAttemptSchema, {}),
        limits: (o?: RequestOptions) => get(`${ws}/execution/limits`, execLimitsSchema, o),
        saveLimits: (body: Record<string, unknown>) =>
          request("PUT", `${ws}/execution/limits`, execLimitsSchema, { body }),
        emergency: (active: boolean, reason: string | null) =>
          post(
            `${ws}/execution/emergency-stop${active ? "" : "/clear"}`,
            z.object({ emergency_stop: z.boolean(), runs_paused: z.number() }).passthrough(),
            { confirm: true, reason },
          ),
        providers: (o?: RequestOptions) =>
          get(
            `${ws}/execution/providers`,
            z
              .object({ items: z.array(execRouteSchema), modes: z.record(z.string(), z.string()) })
              .passthrough(),
            o,
          ),
      };
    },
    testing: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/testing`;
      const ses = (id: string) => `${base}/sessions/${t(id)}`;
      const scn = (id: string) => `${base}/scenarios/${t(id)}`;
      const slow = { timeoutMs: 60_000 };
      return {
        overview: (o?: RequestOptions) => get(`${base}/overview`, testOverviewSchema, o),
        capabilities: (o?: RequestOptions) =>
          get(`${base}/capabilities`, testCapabilitiesSchema.passthrough(), o),
        agents: (o?: RequestOptions) => get(`${base}/agents`, z.array(testAgentSchema), o),
        createSession: (body: Record<string, unknown>) =>
          post(`${base}/sessions`, testSessionSchema, body, slow),
        sessions: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/sessions?${query.toString()}`, z.array(testSessionRowSchema), o),
        session: (id: string, o?: RequestOptions) => get(ses(id), testSessionSchema, o),
        turn: (id: string, text: string, o?: RequestOptions) =>
          post(`${ses(id)}/turn`, testSessionSchema, { text }, { ...slow, ...o }),
        nextScripted: (id: string, o?: RequestOptions) =>
          post(`${ses(id)}/next-scripted`, testSessionSchema, undefined, { ...slow, ...o }),
        voiceTurn: (id: string, audio: Blob, o?: RequestOptions) => {
          const form = new FormData();
          form.append("audio", audio, "caller.webm");
          return request("POST", `${ses(id)}/voice-turn`, testSessionSchema, {
            ...slow,
            ...o,
            body: form,
          });
        },
        turnAudio: (id: string, index: number, o?: RequestOptions) =>
          request<Response>("GET", `${ses(id)}/turns/${index}/audio`, z.any(), {
            ...o,
            raw: true,
            timeoutMs: 30_000,
          }),
        stop: (id: string) => post(`${ses(id)}/stop`, testSessionSchema),
        reset: (id: string) => post(`${ses(id)}/reset`, testSessionSchema),
        events: (id: string, o?: RequestOptions) =>
          get(`${ses(id)}/events`, z.array(testEventSchema), o),
        retrieval: (id: string, o?: RequestOptions) =>
          get(`${ses(id)}/retrieval`, z.array(testRetrievalSchema), o),
        evaluate: (id: string) => post(`${ses(id)}/evaluate`, testEvaluationSchema),
        override: (evaluationId: string, status: string, reason: string) =>
          post(`${base}/evaluations/${t(evaluationId)}/override`, testEvaluationSchema, {
            status,
            reason,
          }),
        annotations: (id: string, o?: RequestOptions) =>
          get(`${ses(id)}/annotations`, z.array(testAnnotationSchema), o),
        annotate: (id: string, body: { turn_index: number | null; label: string; note: string }) =>
          post(`${ses(id)}/annotations`, testAnnotationSchema, body),
        exportSession: (id: string) =>
          request<Response>("GET", `${ses(id)}/export`, z.any(), { raw: true, timeoutMs: 30_000 }),
        removeSession: (id: string) => request("DELETE", ses(id), noContent),
        scenarios: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/scenarios?${query.toString()}`, z.array(testScenarioSchema), o),
        scenario: (id: string, o?: RequestOptions) => get(scn(id), testScenarioSchema, o),
        createScenario: (body: Record<string, unknown>) =>
          post(`${base}/scenarios`, testScenarioSchema, body),
        updateScenario: (id: string, body: Record<string, unknown>) =>
          request("PATCH", scn(id), testScenarioSchema, { body }),
        activateScenario: (id: string) => post(`${scn(id)}/activate`, testScenarioSchema),
        archiveScenario: (id: string) => post(`${scn(id)}/archive`, testScenarioSchema),
        duplicateScenario: (id: string, name: string) =>
          post(`${scn(id)}/duplicate`, testScenarioSchema, { name }),
        suites: (o?: RequestOptions) => get(`${base}/suites`, z.array(testSuiteSchema), o),
        suite: (id: string, o?: RequestOptions) =>
          get(`${base}/suites/${t(id)}`, testSuiteSchema, o),
        createSuite: (body: Record<string, unknown>) =>
          post(`${base}/suites`, testSuiteSchema, body),
        updateSuite: (id: string, body: Record<string, unknown>) =>
          request("PATCH", `${base}/suites/${t(id)}`, testSuiteSchema, { body }),
        startRun: (suiteId: string, body: Record<string, unknown>) =>
          post(`${base}/suites/${t(suiteId)}/runs`, testRunDetailSchema, body),
        suiteRuns: (suiteId: string, o?: RequestOptions) =>
          get(`${base}/suites/${t(suiteId)}/runs`, z.array(testRunSchema), o),
        run: (id: string, o?: RequestOptions) =>
          get(`${base}/suite-runs/${t(id)}`, testRunDetailSchema, o),
        cancelRun: (id: string) => post(`${base}/suite-runs/${t(id)}/cancel`, testRunDetailSchema),
        runReport: (id: string, format: "csv" | "json") =>
          request<Response>("GET", `${base}/suite-runs/${t(id)}/report?format=${format}`, z.any(), {
            raw: true,
            timeoutMs: 30_000,
          }),
        compare: (baseline: string, candidate: string, o?: RequestOptions) =>
          get(
            `${base}/compare?baseline=${encodeURIComponent(baseline)}&candidate=${encodeURIComponent(candidate)}`,
            testCompareSchema,
            o,
          ),
        settings: (o?: RequestOptions) => get(`${base}/settings`, testSettingsSchema, o),
        saveSettings: (body: Record<string, unknown>) =>
          request("PUT", `${base}/settings`, testSettingsSchema, { body }),
      };
    },
    knowledge: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/knowledge`;
      const c = (id: string) => `${base}/collections/${t(id)}`;
      const d = (id: string) => `${base}/documents/${t(id)}`;
      type SearchBody = {
        query: string;
        mode?: "hybrid" | "keyword" | "semantic";
        collection_ids?: string[];
        limit?: number;
      };
      return {
        overview: (o?: RequestOptions) => get(`${base}/overview`, kbOverviewSchema, o),
        collections: (status: "active" | "archived", o?: RequestOptions) =>
          get(`${base}/collections?status=${status}`, z.array(kbCollectionSchema), o),
        collection: (id: string, o?: RequestOptions) => get(c(id), kbCollectionSchema, o),
        createCollection: (body: {
          name: string;
          description?: string;
          purpose?: string;
          language?: string | null;
          access: "all_members" | "restricted";
        }) => post(`${base}/collections`, kbCollectionSchema, body),
        updateCollection: (id: string, body: Record<string, unknown>) =>
          request("PATCH", c(id), kbCollectionSchema, { body }),
        archiveCollection: (id: string) => post(`${c(id)}/archive`, kbCollectionSchema),
        restoreCollection: (id: string) => post(`${c(id)}/restore`, kbCollectionSchema),
        deleteCollection: (id: string) => request("DELETE", c(id), noContent),
        documents: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/documents?${query.toString()}`, kbDocumentListSchema, o),
        document: (id: string, o?: RequestOptions) => get(d(id), kbDocumentDetailSchema, o),
        preview: (id: string, o?: RequestOptions) => get(`${d(id)}/preview`, kbPreviewSchema, o),
        upload: (
          collectionId: string,
          file: File,
          opts: { title?: string; allowDuplicate?: boolean },
        ) => {
          const form = new FormData();
          form.append("file", file);
          form.append("collection_id", collectionId);
          if (opts.title) form.append("title", opts.title);
          if (opts.allowDuplicate) form.append("allow_duplicate", "true");
          return request("POST", `${base}/documents/upload`, kbDocumentDetailSchema, {
            body: form,
            timeoutMs: 120_000,
          });
        },
        paste: (body: {
          collection_id: string;
          title: string;
          text: string;
          language?: string | null;
          allow_duplicate?: boolean;
        }) => post(`${base}/documents/text`, kbDocumentDetailSchema, body),
        updateDocument: (id: string, body: Record<string, unknown>) =>
          request("PATCH", d(id), kbDocumentDetailSchema, { body }),
        reprocess: (id: string) => post(`${d(id)}/reprocess`, kbDocumentDetailSchema),
        archiveDocument: (id: string) => post(`${d(id)}/archive`, kbDocumentDetailSchema),
        restoreDocument: (id: string) => post(`${d(id)}/restore`, kbDocumentDetailSchema),
        deleteDocument: (id: string) => request("DELETE", d(id), noContent),
        retryJob: (id: string) => post(`${base}/jobs/${t(id)}/retry`, kbJobSchema),
        cancelJob: (id: string) => post(`${base}/jobs/${t(id)}/cancel`, kbJobSchema),
        search: (body: SearchBody) => post(`${base}/search`, kbSearchSchema, body),
        diagnostics: (body: SearchBody) =>
          post(`${base}/retrieval/diagnostics`, kbDiagnosticsSchema, body),
      };
    },
    voice: (tenantId: string) => {
      const base = `/tenants/${t(tenantId)}/voice`;
      return {
        engine: (o?: RequestOptions) => get(`${base}/engine`, voiceEngineSchema, o),
        check: (voiceId: string) =>
          post(
            `${base}/engine/check`,
            voiceCheckSchema,
            { voice_id: voiceId },
            { timeoutMs: 45_000 },
          ),
        sessions: (query: URLSearchParams, o?: RequestOptions) =>
          get(`${base}/sessions?${query.toString()}`, voiceSessionListSchema, o),
        session: (id: string, o?: RequestOptions) =>
          get(`${base}/sessions/${t(id)}`, voiceSessionDetailSchema, o),
        terminate: (id: string) => post(`${base}/sessions/${t(id)}/terminate`, voiceSessionSchema),
        diagnostics: (hours: number, o?: RequestOptions) =>
          get(`${base}/diagnostics?hours=${hours}`, voiceDiagnosticsSchema, o),
        testCall: (body: {
          provider_id: string;
          from_number_id: string;
          to: string;
          idempotency_key: string;
          voice_id: string;
          language: "multi" | "hi" | "en";
          instructions?: string;
          disclosure_text?: string;
          llm_model: "claude-opus-5-5" | "claude-haiku-5-5";
          persist_transcripts: boolean;
          kb_collection_ids?: string[];
          agent_id?: string;
          voice_profile_id?: string;
          voice_stability?: number;
          voice_similarity?: number;
          voice_style?: number;
          voice_speed?: number;
          output_gain_db?: number;
        }) => post(`${base}/test-calls`, voiceTestCallSchema, body, { timeoutMs: 45_000 }),
      };
    },
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
/** The subset used by the system status poller (lets tests fake only these). */
export type SystemApi = Pick<ApiClient, "health" | "ready" | "version">;

export const api: ApiClient = createApiClient();
