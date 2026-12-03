import { z } from "zod";

/** Typed contracts mirroring apps/api/app/schemas/*. Keep in sync with OpenAPI. */

export const apiErrorSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    request_id: z.string().nullable(),
    details: z.unknown().optional(),
  }),
});
export type ApiErrorBody = z.infer<typeof apiErrorSchema>;

export const healthSchema = z.object({
  status: z.literal("ok"),
  service: z.string(),
  version: z.string(),
});
export type HealthResponse = z.infer<typeof healthSchema>;

export const dependencyStatusSchema = z.object({
  name: z.string(),
  status: z.enum(["ok", "unavailable"]),
  latency_ms: z.number().nullable().optional(),
  detail: z.string().nullable().optional(),
});
export type DependencyStatus = z.infer<typeof dependencyStatusSchema>;

export const readinessSchema = z.object({
  status: z.enum(["ready", "not_ready"]),
  service: z.string(),
  checks: z.array(dependencyStatusSchema),
  migration_revision: z.string().nullable().optional(),
});
export type ReadinessResponse = z.infer<typeof readinessSchema>;

export const versionSchema = z.object({
  service: z.string(),
  version: z.string(),
  commit: z.string(),
  build_time: z.string(),
  api_version: z.string(),
  environment: z.string(),
});
export type VersionResponse = z.infer<typeof versionSchema>;

// ---------------------------------------------------------------------------
// Phase 2 — authentication, sessions, security events (apps/api/app/schemas/auth.py)
// ---------------------------------------------------------------------------

export const acceptedSchema = z.object({ status: z.literal("accepted"), message: z.string() });
export type AcceptedResponse = z.infer<typeof acceptedSchema>;

export const statusSchema = z.object({ status: z.literal("ok"), message: z.string() });
export type StatusResponse = z.infer<typeof statusSchema>;

export const activeTenantSchema = z.object({
  id: z.string(),
  name: z.string(),
  slug: z.string(),
  status: z.enum(["active", "suspended", "archived"]),
  role: z.string(),
  role_name: z.string(),
  permissions: z.array(z.string()),
});
export type ActiveTenant = z.infer<typeof activeTenantSchema>;

export const meSchema = z.object({
  user: z.object({
    id: z.string(),
    email: z.string(),
    full_name: z.string(),
    email_verified: z.boolean(),
    created_at: z.string(),
  }),
  roles: z.array(z.string()),
  permissions: z.array(z.string()),
  session: z.object({
    id: z.string(),
    created_at: z.string(),
    expires_at: z.string(),
    idle_expires_at: z.string(),
  }),
  active_tenant: activeTenantSchema.nullable(),
  mfa: z.object({ available: z.boolean(), enabled: z.boolean() }),
});
export type Me = z.infer<typeof meSchema>;

export const sessionSchema = z.object({
  id: z.string(),
  created_at: z.string(),
  last_seen_at: z.string(),
  expires_at: z.string(),
  ip_address: z.string().nullable(),
  device: z.string(),
  current: z.boolean(),
});
export type SessionInfo = z.infer<typeof sessionSchema>;
export const sessionListSchema = z.object({ sessions: z.array(sessionSchema) });

export const revokeAllSchema = z.object({ revoked: z.number().int() });

export const securityEventSchema = z.object({
  id: z.string(),
  created_at: z.string(),
  event_type: z.string(),
  outcome: z.enum(["success", "failure"]),
  user_id: z.string().nullable(),
  actor_user_id: z.string().nullable(),
  ip_address: z.string().nullable(),
  device: z.string(),
  details: z.record(z.string(), z.unknown()),
});
export type SecurityEvent = z.infer<typeof securityEventSchema>;
export const securityEventListSchema = z.object({
  events: z.array(securityEventSchema),
  next_before: z.string().nullable(),
});
export type SecurityEventList = z.infer<typeof securityEventListSchema>;

/** `details` shape for `weak_password` errors. */
export const passwordProblemsSchema = z.object({ problems: z.array(z.string()) });

// ---------------------------------------------------------------------------
// Phase 3 — workspaces (apps/api/app/schemas/tenant.py)
// ---------------------------------------------------------------------------

export const tenantSummarySchema = z.object({
  id: z.string(),
  name: z.string(),
  slug: z.string(),
  status: z.string(),
  role: z.string(),
  role_name: z.string(),
  active: z.boolean(),
});
export type TenantSummary = z.infer<typeof tenantSummarySchema>;
export const tenantListSchema = z.object({ tenants: z.array(tenantSummarySchema) });

export const tenantSettingsSchema = z.object({
  timezone: z.string().nullable().optional(),
  locale: z.string().nullable().optional(),
  business_type: z.string().nullable().optional(),
});
export const tenantDetailSchema = z.object({
  id: z.string(),
  name: z.string(),
  slug: z.string(),
  status: z.string(),
  created_at: z.string(),
  role: z.string(),
  role_name: z.string(),
  permissions: z.array(z.string()),
  settings: tenantSettingsSchema.nullable(),
});
export type TenantDetail = z.infer<typeof tenantDetailSchema>;

export const slugCheckSchema = z.object({
  slug: z.string(),
  available: z.boolean(),
  reason: z.string().nullable().optional(),
});
export type SlugCheck = z.infer<typeof slugCheckSchema>;

export const memberSchema = z.object({
  id: z.string(),
  user_id: z.string(),
  full_name: z.string(),
  email: z.string(),
  role: z.string(),
  role_name: z.string(),
  status: z.string(),
  joined_at: z.string().nullable(),
  is_you: z.boolean(),
});
export type Member = z.infer<typeof memberSchema>;
export const memberListSchema = z.object({ members: z.array(memberSchema) });

export const tenantRoleSchema = z.object({
  key: z.string(),
  name: z.string(),
  description: z.string(),
  permissions: z.array(z.string()),
});
export type TenantRole = z.infer<typeof tenantRoleSchema>;
export const tenantRoleListSchema = z.object({ roles: z.array(tenantRoleSchema) });

export const invitationSchema = z.object({
  id: z.string(),
  email: z.string(),
  role: z.string(),
  role_name: z.string(),
  status: z.string(),
  expires_at: z.string(),
  expired: z.boolean(),
  invited_by: z.string().nullable(),
  created_at: z.string(),
});
export type Invitation = z.infer<typeof invitationSchema>;
export const invitationListSchema = z.object({ invitations: z.array(invitationSchema) });

export const invitationPreviewSchema = z.object({
  workspace_name: z.string(),
  role_name: z.string(),
  invited_by: z.string().nullable(),
  email_hint: z.string(),
  expires_at: z.string(),
});
export type InvitationPreview = z.infer<typeof invitationPreviewSchema>;

export const tenantAuditEventSchema = z.object({
  id: z.string(),
  created_at: z.string(),
  event_type: z.string(),
  actor_user_id: z.string().nullable(),
  actor_name: z.string().nullable(),
  resource_type: z.string().nullable(),
  resource_id: z.string().nullable(),
  details: z.record(z.string(), z.unknown()),
});
export type TenantAuditEvent = z.infer<typeof tenantAuditEventSchema>;
export const tenantAuditListSchema = z.object({
  events: z.array(tenantAuditEventSchema),
  next_before: z.string().nullable(),
});

// ---------------------------------------------------------------------------
// Phase 4 — Control Center (apps/api/app/schemas/dashboard.py)
// ---------------------------------------------------------------------------

export const dashboardRangeSchema = z.enum(["today", "7d", "30d"]);
export type DashboardRange = z.infer<typeof dashboardRangeSchema>;

export const periodSchema = z.object({
  range: dashboardRangeSchema,
  timezone: z.string(),
  start: z.string(),
  end: z.string(),
  previous_start: z.string(),
  previous_end: z.string(),
  granularity: z.enum(["hour", "day"]),
});
export type Period = z.infer<typeof periodSchema>;

export const metricSchema = z.object({
  key: z.string(),
  label: z.string(),
  status: z.enum(["ok", "unavailable", "restricted"]),
  value: z.number().nullable(),
  previous_value: z.number().nullable(),
  unit: z.string(),
  definition: z.string(),
  source: z.string(),
  available_in_phase: z.number().nullable(),
});
export type Metric = z.infer<typeof metricSchema>;

export const overviewSchema = z.object({
  tenant_id: z.string(),
  generated_at: z.string(),
  definitions_version: z.string(),
  period: periodSchema,
  kpis: z.array(metricSchema),
});
export type Overview = z.infer<typeof overviewSchema>;

export const chartSchema = z.object({
  series: z.enum(["workspace_activity", "calls"]),
  available: z.boolean(),
  available_in_phase: z.number().nullable().optional(),
  period: periodSchema,
  buckets: z.array(z.object({ start: z.string(), count: z.number() })),
  total: z.number(),
  generated_at: z.string(),
});
export type ChartData = z.infer<typeof chartSchema>;

export const healthStatusSchema = z.enum([
  "operational",
  "degraded",
  "offline",
  "not_configured",
  "unknown",
]);
export type HealthStatus = z.infer<typeof healthStatusSchema>;
export const healthItemSchema = z.object({
  key: z.string(),
  label: z.string(),
  status: healthStatusSchema,
  detail: z.string(),
  source: z.string(),
  checked_at: z.string().nullable(),
  available_in_phase: z.number().nullable(),
});
export type HealthItem = z.infer<typeof healthItemSchema>;
export const systemHealthSchema = z.object({
  overall: healthStatusSchema,
  generated_at: z.string(),
  items: z.array(healthItemSchema),
});
export type SystemHealth = z.infer<typeof systemHealthSchema>;

export const feedItemSchema = z.object({
  id: z.string(),
  created_at: z.string(),
  event_type: z.string(),
  title: z.string(),
  detail: z.string().nullable(),
  actor_name: z.string().nullable(),
});
export type FeedItem = z.infer<typeof feedItemSchema>;
export const activityFeedSchema = z.object({
  items: z.array(feedItemSchema),
  next_before: z.string().nullable(),
  generated_at: z.string(),
});
export type ActivityFeed = z.infer<typeof activityFeedSchema>;

export const unavailableWidgetSchema = z.object({
  available: z.literal(false),
  status: z.literal("not_configured"),
  reason: z.string(),
  available_in_phase: z.number(),
  items: z.array(z.record(z.string(), z.string())),
  generated_at: z.string(),
});
export type UnavailableWidget = z.infer<typeof unavailableWidgetSchema>;

// ---------------------------------------------------------------------------
// Phase 5 — CRM (apps/api/app/schemas/crm.py)
// ---------------------------------------------------------------------------

export const LEAD_STATUSES = [
  "new",
  "contacted",
  "interested",
  "follow_up",
  "qualified",
  "appointment_pending",
  "converted",
  "not_interested",
] as const;
export const LEAD_SOURCES = [
  "manual",
  "import",
  "website",
  "referral",
  "event",
  "partner",
  "other",
] as const;
export const TAG_COLORS = [
  "slate",
  "blue",
  "teal",
  "green",
  "amber",
  "red",
  "violet",
  "pink",
] as const;

export const tagSchema = z.object({ id: z.string(), name: z.string(), color_key: z.string() });
export type Tag = z.infer<typeof tagSchema>;
export const tagWithUsageSchema = tagSchema.extend({ lead_count: z.number() });
export type TagWithUsage = z.infer<typeof tagWithUsageSchema>;

export const leadSchema = z.object({
  id: z.string(),
  name: z.string(),
  first_name: z.string().nullable(),
  last_name: z.string().nullable(),
  display_name: z.string().nullable(),
  phone: z.string().nullable(),
  email: z.string().nullable(),
  contact_masked: z.boolean(),
  company_name: z.string().nullable(),
  job_title: z.string().nullable(),
  website: z.string().nullable(),
  address: z.record(z.string(), z.unknown()),
  source: z.string(),
  source_detail: z.string().nullable(),
  preferred_language: z.string().nullable(),
  status: z.string(),
  priority: z.string().nullable(),
  assigned_user_id: z.string().nullable(),
  assigned_user_name: z.string().nullable(),
  consent_status: z.string(),
  consent_source: z.string().nullable(),
  consent_scope: z.string().nullable(),
  consent_at: z.string().nullable(),
  do_not_contact: z.boolean(),
  dnc_reason: z.string().nullable(),
  dnc_at: z.string().nullable(),
  contact_eligibility: z.enum(["eligible", "restricted", "unknown"]),
  next_action_at: z.string().nullable(),
  next_action_note: z.string().nullable(),
  tags: z.array(tagSchema),
  custom_fields: z.record(z.string(), z.unknown()).nullable().optional(),
  last_activity_at: z.string().nullable(),
  archived_at: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  can_edit: z.boolean(),
});
export type Lead = z.infer<typeof leadSchema>;
export const leadListSchema = z.object({
  items: z.array(leadSchema),
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
});
export type LeadList = z.infer<typeof leadListSchema>;

export const noteSchema = z.object({
  id: z.string(),
  body: z.string(),
  author_user_id: z.string().nullable(),
  author_name: z.string().nullable(),
  created_at: z.string(),
  can_delete: z.boolean(),
});
export type Note = z.infer<typeof noteSchema>;

export const leadActivitySchema = z.object({
  items: z.array(
    z.object({
      id: z.string(),
      event_type: z.string(),
      actor_name: z.string().nullable(),
      details: z.record(z.string(), z.unknown()),
      created_at: z.string(),
    }),
  ),
  next_before: z.string().nullable(),
});
export type LeadActivity = z.infer<typeof leadActivitySchema>;

export const customFieldSchema = z.object({
  id: z.string(),
  field_key: z.string(),
  label: z.string(),
  field_type: z.enum(["text", "number", "date", "boolean", "select", "multi_select"]),
  options: z.array(z.string()),
  required: z.boolean(),
  position: z.number(),
});
export type CustomField = z.infer<typeof customFieldSchema>;

export const assigneeSchema = z.object({ user_id: z.string(), name: z.string(), role: z.string() });
export type Assignee = z.infer<typeof assigneeSchema>;

export const crmOverviewSchema = z.object({
  total: z.number(),
  by_status: z.record(z.string(), z.number()),
  unassigned: z.number(),
  assigned_to_me: z.number(),
  do_not_contact: z.number(),
  eligible: z.number(),
  follow_ups_due: z.number(),
  new_last_7_days: z.number(),
  archived: z.number(),
});
export type CrmOverview = z.infer<typeof crmOverviewSchema>;

export const bulkResultSchema = z.object({
  matched: z.number(),
  succeeded: z.number(),
  failed: z.array(z.record(z.string(), z.string())),
});
export type BulkResult = z.infer<typeof bulkResultSchema>;

export const importJobSchema = z.object({
  id: z.string(),
  file_name: z.string(),
  file_type: z.string(),
  status: z.enum(["uploaded", "running", "completed", "failed"]),
  headers: z.array(z.string()),
  sample: z.array(z.array(z.string())),
  suggested_mapping: z.record(z.string(), z.string()),
  mapping: z.record(z.string(), z.string()).nullable(),
  duplicate_policy: z.string().nullable(),
  total_rows: z.number(),
  valid_rows: z.number(),
  invalid_rows: z.number(),
  duplicate_rows: z.number(),
  created_rows: z.number(),
  updated_rows: z.number(),
  skipped_rows: z.number(),
  error_message: z.string().nullable(),
  created_at: z.string(),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  targets: z.record(z.string(), z.string()),
});
export type ImportJob = z.infer<typeof importJobSchema>;

export const importPreviewSchema = z.object({
  job: importJobSchema,
  valid_rows: z.number(),
  invalid_rows: z.number(),
  duplicate_rows: z.number(),
  new_rows: z.number(),
  errors: z.array(z.object({ row_number: z.number(), field: z.string(), message: z.string() })),
  duplicates: z.array(
    z.object({
      row_number: z.number(),
      matched_lead_id: z.string().nullable(),
      in_file: z.boolean(),
    }),
  ),
});
export type ImportPreview = z.infer<typeof importPreviewSchema>;

export const importErrorSchema = z.object({
  row_number: z.number(),
  error_code: z.string(),
  error_message: z.string(),
  field: z.string().nullable(),
});
export type ImportRowError = z.infer<typeof importErrorSchema>;

/** `details.candidates` on 409 duplicate_lead errors. */
export const duplicateCandidatesSchema = z.object({
  candidates: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      matched_on: z.array(z.string()),
      archived: z.boolean(),
    }),
  ),
});

// ---------------------------------------------------------------------------
// Phase 6 — Telephony (apps/api/app/api/v1/endpoints/telephony.py)
// ---------------------------------------------------------------------------

export const liveCallsSchema = z.object({
  available: z.literal(true),
  status: z.enum(["ok", "restricted"]),
  reason: z.string().nullable(),
  items: z.array(
    z.object({
      id: z.string(),
      status: z.string(),
      direction: z.string(),
      destination_masked: z.string(),
      source_type: z.string(),
      created_at: z.string(),
      answered_at: z.string().nullable(),
    }),
  ),
  generated_at: z.string(),
});
export type LiveCalls = z.infer<typeof liveCallsSchema>;

export const providerTypeSchema = z.object({
  key: z.string(),
  name: z.string(),
  description: z.string(),
  docs_url: z.string(),
  fields: z.array(
    z.object({
      key: z.string(),
      label: z.string(),
      secret: z.boolean(),
      help: z.string(),
      pattern: z.string(),
    }),
  ),
});
export type ProviderType = z.infer<typeof providerTypeSchema>;

export const providerSchema = z.object({
  id: z.string(),
  provider_key: z.string(),
  provider_name: z.string(),
  display_name: z.string(),
  environment: z.enum(["sandbox", "production"]),
  status: z.string(),
  enabled: z.boolean(),
  capabilities: z.record(z.string(), z.unknown()),
  config_public: z.record(z.string(), z.unknown()),
  credential_hint: z.string().nullable(),
  last_test_at: z.string().nullable(),
  last_test_result: z.string().nullable(),
  last_test_message: z.string().nullable(),
  last_event_at: z.string().nullable(),
  webhook_url: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Provider = z.infer<typeof providerSchema>;

export const diagnosticsSchema = z.object({
  provider_id: z.string(),
  status: z.string(),
  enabled: z.boolean(),
  webhook_url: z.string(),
  last_event_at: z.string().nullable(),
  checks: z.array(
    z.object({ key: z.string(), label: z.string(), ok: z.boolean(), detail: z.string() }),
  ),
  webhook_counts: z.record(z.string(), z.number()),
  avg_event_latency_s: z.number().nullable(),
  calls_24h: z.record(z.string(), z.number()),
  connected_rate_24h: z.number().nullable(),
});
export type Diagnostics = z.infer<typeof diagnosticsSchema>;

export const webhookEventSchema = z.object({
  id: z.string(),
  event_type: z.string(),
  provider_event_id: z.string(),
  processing_status: z.enum(["received", "processed", "ignored", "failed"]),
  attempt_count: z.number(),
  last_error: z.string().nullable(),
  received_at: z.string(),
  provider_timestamp: z.string().nullable(),
});
export type WebhookEvent = z.infer<typeof webhookEventSchema>;

export const telephonyAuditEventSchema = z.object({
  id: z.string(),
  created_at: z.string(),
  event_type: z.string(),
  actor_name: z.string().nullable(),
  details: z.record(z.string(), z.unknown()),
});
export type TelephonyAuditEvent = z.infer<typeof telephonyAuditEventSchema>;

export const numberSchema = z.object({
  id: z.string(),
  provider_id: z.string(),
  provider_resource_id: z.string(),
  number: z.string().nullable(),
  masked: z.boolean(),
  display_label: z.string().nullable(),
  country: z.string().nullable(),
  capabilities: z.record(z.string(), z.unknown()),
  purpose: z.string().nullable(),
  enabled: z.boolean(),
  status: z.enum(["active", "inactive", "released"]),
  last_verified_at: z.string().nullable(),
});
export type PhoneNumber = z.infer<typeof numberSchema>;

export const callSchema = z.object({
  id: z.string(),
  provider_id: z.string(),
  provider_call_id: z.string().nullable(),
  direction: z.string(),
  from_number: z.string().nullable(),
  destination: z.string(),
  lead_id: z.string().nullable(),
  source_type: z.string(),
  status: z.string(),
  provider_status: z.string().nullable(),
  terminal: z.boolean(),
  start_requested_at: z.string().nullable(),
  ring_started_at: z.string().nullable(),
  answered_at: z.string().nullable(),
  ended_at: z.string().nullable(),
  duration_seconds: z.number().nullable(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable(),
  created_at: z.string(),
  // Phase 7: how the agent's audio reaches the call, and the agent leg's own status.
  channel: z.string().default("provider_message"),
  agent_leg_status: z.string().nullable().default(null),
  initiated_by_user_id: z.string().nullable().default(null),
});
export type Call = z.infer<typeof callSchema>;

export const callEventSchema = z.object({
  id: z.string(),
  event_type: z.string(),
  status: z.string().nullable(),
  provider_status: z.string().nullable(),
  applied: z.boolean(),
  event_timestamp: z.string().nullable(),
  received_at: z.string(),
});
export type CallEvent = z.infer<typeof callEventSchema>;

export const callDetailSchema = z.object({ call: callSchema, events: z.array(callEventSchema) });
export type CallDetail = z.infer<typeof callDetailSchema>;

export const callListSchema = z.object({
  items: z.array(callSchema),
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
});
export type CallList = z.infer<typeof callListSchema>;

// ---------------------------------------------------------------------------
// Phase 7 — Dialer (apps/api/app/api/v1/endpoints/dialer.py)
// ---------------------------------------------------------------------------

export const dialerChannelSchema = z.enum(["phone_bridge", "softphone"]);
export type DialerChannel = z.infer<typeof dialerChannelSchema>;

export const dialerConfigSchema = z.object({
  providers: z.array(
    z.object({
      id: z.string(),
      display_name: z.string(),
      provider_key: z.string(),
      environment: z.string(),
      status: z.string(),
      usable: z.boolean(),
      reason: z.string().nullable(),
      phone_bridge: z.boolean(),
      softphone: z.boolean(),
      hangup: z.boolean(),
      numbers: z.array(
        z.object({
          id: z.string(),
          number: z.string().nullable(),
          label: z.string().nullable(),
          country: z.string().nullable(),
          usable: z.boolean(),
          reason: z.string().nullable(),
        }),
      ),
    }),
  ),
  channels: z.record(
    z.string(),
    z.object({ available: z.boolean(), reason: z.string().nullable() }),
  ),
  default_channel: dialerChannelSchema.nullable(),
  default_provider_id: z.string().nullable(),
  default_number_id: z.string().nullable(),
  settings: z.object({
    bridge_phone: z.string().nullable(),
    preferred_channel: dialerChannelSchema.nullable(),
    default_provider_id: z.string().nullable(),
    default_number_id: z.string().nullable(),
  }),
  default_region: z.string().nullable(),
  timezone: z.string(),
});
export type DialerConfig = z.infer<typeof dialerConfigSchema>;

export const leadSummarySchema = z.object({
  id: z.string(),
  name: z.string(),
  company: z.string().nullable(),
  phone: z.string().nullable(),
  phone_masked: z.boolean(),
  status: z.string(),
  eligibility: z.string(),
  do_not_contact: z.boolean(),
  consent_status: z.string(),
});
export type LeadSummary = z.infer<typeof leadSummarySchema>;

export const destinationCheckSchema = z.object({
  input: z.string(),
  valid: z.boolean(),
  e164: z.string().nullable(),
  international: z.string().nullable(),
  national: z.string().nullable(),
  region: z.string().nullable(),
  number_type: z.string().nullable(),
  reason: z.string().nullable(),
  lead: leadSummarySchema.nullable(),
});
export type DestinationCheck = z.infer<typeof destinationCheckSchema>;

export const dialerContactSchema = leadSummarySchema.extend({
  assigned_to: z.string().nullable(),
  tags: z.array(z.object({ name: z.string(), color: z.string() })),
});
export type DialerContact = z.infer<typeof dialerContactSchema>;

export const contactContextSchema = dialerContactSchema.extend({
  priority: z.string().nullable(),
  next_action_at: z.string().nullable(),
  next_action_note: z.string().nullable(),
  last_activity_at: z.string().nullable(),
  recent_calls: z.array(
    z.object({
      id: z.string(),
      status: z.string(),
      created_at: z.string(),
      duration_seconds: z.number().nullable(),
      disposition: z.string().nullable(),
    }),
  ),
  recent_activity: z.array(z.object({ event_type: z.string(), created_at: z.string() })),
});
export type ContactContext = z.infer<typeof contactContextSchema>;

export const dialerCallSchema = callSchema.extend({
  lead_name: z.string().nullable(),
  owner_name: z.string().nullable(),
  disposition: z.string().nullable(),
  note_count: z.number(),
});
export type DialerCall = z.infer<typeof dialerCallSchema>;

export const dialerCallListSchema = z.object({
  items: z.array(dialerCallSchema),
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
});
export type DialerCallList = z.infer<typeof dialerCallListSchema>;

export const callNoteSchema = z.object({
  id: z.string(),
  body: z.string(),
  author_id: z.string().nullable(),
  author_name: z.string().nullable(),
  created_at: z.string(),
  edited_at: z.string().nullable(),
  can_edit: z.boolean(),
});
export type CallNote = z.infer<typeof callNoteSchema>;

export const dispositionSchema = z.object({
  code: z.string(),
  note: z.string().nullable(),
  user_name: z.string().nullable(),
  updated_at: z.string(),
});
export type Disposition = z.infer<typeof dispositionSchema>;

export const followUpSchema = z.object({
  id: z.string(),
  follow_up_at: z.string(),
  timezone: z.string(),
  note: z.string().nullable(),
  status: z.enum(["pending", "done", "cancelled"]),
  created_by_name: z.string().nullable(),
  created_at: z.string(),
});
export type FollowUp = z.infer<typeof followUpSchema>;

export const dialerCallDetailSchema = z.object({
  call: dialerCallSchema,
  events: z.array(callEventSchema),
  notes: z.array(callNoteSchema),
  disposition: dispositionSchema.nullable(),
  follow_ups: z.array(followUpSchema),
  lead: leadSummarySchema.nullable(),
  provider_name: z.string().nullable(),
  caller_label: z.string().nullable(),
  can_hangup: z.boolean(),
  disposition_codes: z.array(z.string()),
});
export type DialerCallDetail = z.infer<typeof dialerCallDetailSchema>;

export const favoriteSchema = z.object({
  id: z.string(),
  display_name: z.string(),
  destination: z.string(),
  lead_id: z.string().nullable(),
  lead_name: z.string().nullable(),
  sort_order: z.number(),
});
export type Favorite = z.infer<typeof favoriteSchema>;

export const softphoneTokenSchema = z.object({
  token: z.string(),
  identity: z.string(),
  provider_id: z.string(),
  expires_at: z.string(),
});
export type SoftphoneToken = z.infer<typeof softphoneTokenSchema>;

// ------------------------------------------------------------------ Phase 8: AI voice engine

export const voiceComponentSchema = z.object({
  provider: z.string(),
  model: z.string(),
  configured: z.boolean(),
  verified: z.boolean(),
  reason: z.string().nullable(),
});
export const voiceEngineSchema = z.object({
  ready: z.boolean(),
  reason: z.string().nullable(),
  components: z.record(z.string(), voiceComponentSchema),
});
export type VoiceEngine = z.infer<typeof voiceEngineSchema>;

export const voiceSessionSchema = z.object({
  id: z.string(),
  call_id: z.string().nullable(),
  state: z.string(),
  active: z.boolean(),
  environment: z.string(),
  stt: z.string(),
  llm: z.string(),
  tts: z.string(),
  started_at: z.string().nullable(),
  ended_at: z.string().nullable(),
  duration_s: z.number().nullable(),
  termination_reason: z.string().nullable(),
  error: z.string().nullable(),
  response_ms_p50: z.number().nullable(),
  created_at: z.string(),
});
export type VoiceSession = z.infer<typeof voiceSessionSchema>;
export const voiceSessionListSchema = z.object({
  items: z.array(voiceSessionSchema),
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
});
export type VoiceSessionList = z.infer<typeof voiceSessionListSchema>;

const latencySchema = z.record(
  z.string(),
  z.object({
    count: z.number(),
    p50: z.number().nullable(),
    p90: z.number().nullable(),
    p95: z.number().nullable(),
    max: z.number().nullable(),
  }),
);
export type VoiceLatency = z.infer<typeof latencySchema>;

export const voiceSessionDetailSchema = z.object({
  session: voiceSessionSchema,
  events: z.array(
    z.object({
      seq: z.number(),
      event_type: z.string(),
      at: z.string(),
      details: z.record(z.string(), z.unknown()),
    }),
  ),
  latency: latencySchema,
  counters: z.record(z.string(), z.unknown()),
  transcript_stored: z.boolean(),
  transcript: z
    .array(
      z.object({
        seq: z.number(),
        speaker: z.string(),
        text: z.string().nullable(),
        interrupted: z.boolean(),
      }),
    )
    .nullable(),
});
export type VoiceSessionDetail = z.infer<typeof voiceSessionDetailSchema>;

export const voiceDiagnosticsSchema = z.object({
  window_hours: z.number(),
  sessions: z.number(),
  by_state: z.record(z.string(), z.number()),
  by_reason: z.record(z.string(), z.number()),
  latency: latencySchema,
  errors: z.record(z.string(), z.number()),
});
export type VoiceDiagnostics = z.infer<typeof voiceDiagnosticsSchema>;

export const voiceCheckSchema = z.record(
  z.string(),
  z.object({ ok: z.boolean(), code: z.string().nullable(), message: z.string().nullable() }),
);
export type VoiceCheck = z.infer<typeof voiceCheckSchema>;

export const voiceTestCallSchema = z.object({
  call: callSchema,
  session_id: z.string().nullable(),
});

// ------------------------------------------------------------------ Phase 9: knowledge base

export const kbOverviewSchema = z.object({
  collections: z.number(),
  documents: z.number(),
  by_status: z.record(z.string(), z.number()),
  failed_jobs: z.number(),
  last_updated: z.string().nullable(),
  storage_bytes: z.number().nullable(),
  embeddings: z.object({
    provider: z.string(),
    model: z.string(),
    dimension: z.number(),
    configured: z.boolean(),
    semantic_search: z.boolean(),
    reason: z.string().nullable(),
  }),
  capabilities: z.record(z.string(), z.record(z.string(), z.unknown())),
  url_ingestion: z.boolean(),
  limits: z.object({
    max_upload_bytes: z.number(),
    max_pages: z.number(),
    max_csv_rows: z.number(),
    max_chunk_tokens: z.number(),
    chunk_overlap_tokens: z.number(),
    max_text_chars: z.number(),
  }),
});
export type KbOverview = z.infer<typeof kbOverviewSchema>;

export const kbCollectionSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  purpose: z.string().nullable(),
  language: z.string().nullable(),
  status: z.string(),
  access: z.string(),
  documents: z.number(),
  chunks: z.number(),
  by_status: z.record(z.string(), z.number()),
  last_updated: z.string().nullable(),
  created_at: z.string(),
  member_ids: z.array(z.string()).nullable(),
});
export type KbCollection = z.infer<typeof kbCollectionSchema>;

export const kbJobSchema = z.object({
  id: z.string(),
  document_id: z.string().nullable(),
  job_type: z.string(),
  status: z.string(),
  stage: z.string().nullable(),
  attempt_count: z.number(),
  max_attempts: z.number(),
  error_code: z.string().nullable(),
  safe_error: z.string().nullable(),
  stage_timestamps: z.record(z.string(), z.unknown()),
  created_at: z.string(),
  updated_at: z.string(),
});
export type KbJob = z.infer<typeof kbJobSchema>;

export const kbDocumentSchema = z.object({
  id: z.string(),
  collection_id: z.string(),
  title: z.string(),
  source_type: z.string(),
  source_name: z.string().nullable(),
  status: z.string(),
  language: z.string().nullable(),
  tags: z.array(z.string()),
  priority: z.number(),
  review_by: z.string().nullable(),
  size_bytes: z.number(),
  safe_error: z.string().nullable(),
  archived: z.boolean(),
  has_searchable_version: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type KbDocument = z.infer<typeof kbDocumentSchema>;

export const kbDocumentListSchema = z.object({
  items: z.array(kbDocumentSchema),
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
});

export const kbDocumentDetailSchema = z.object({
  document: kbDocumentSchema,
  versions: z.array(
    z.object({
      id: z.string(),
      version_number: z.number(),
      status: z.string(),
      size_bytes: z.number(),
      chunk_count: z.number(),
      extraction: z.record(z.string(), z.unknown()),
      processing_version: z.string().nullable(),
      embedding_model: z.string().nullable(),
      current: z.boolean(),
      created_at: z.string(),
      ready_at: z.string().nullable(),
    }),
  ),
  jobs: z.array(kbJobSchema),
});
export type KbDocumentDetail = z.infer<typeof kbDocumentDetailSchema>;

export const kbPreviewSchema = z.object({
  text: z.string(),
  chunks: z.number(),
  truncated: z.boolean(),
  version: z.number().nullable(),
});

const kbHitSchema = z.object({
  chunk_id: z.string(),
  document_id: z.string(),
  collection_id: z.string(),
  title: z.string(),
  collection: z.string(),
  snippet: z.string(),
  anchor: z.string().nullable(),
  priority: z.number(),
  updated_at: z.string(),
  stale: z.boolean(),
  score: z.number(),
});
export const kbSearchSchema = z.object({
  hits: z.array(kbHitSchema),
  mode: z.string(),
  semantic_available: z.boolean(),
  degraded_reason: z.string().nullable(),
});
export type KbSearch = z.infer<typeof kbSearchSchema>;

export const kbDiagnosticsSchema = kbSearchSchema.extend({
  hits: z.array(
    kbHitSchema.extend({
      version_id: z.string(),
      text: z.string(),
      anchors: z.record(z.string(), z.unknown()),
      keyword_rank: z.number().nullable(),
      keyword_score: z.number().nullable(),
      semantic_rank: z.number().nullable(),
      semantic_distance: z.number().nullable(),
    }),
  ),
  diagnostics: z.record(z.string(), z.unknown()),
  filters_applied: z.record(z.string(), z.unknown()),
  index: z.record(z.string(), z.unknown()),
});
export type KbDiagnostics = z.infer<typeof kbDiagnosticsSchema>;

// ------------------------------------------------------------------ Phase 10: AI agents

export const agentSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  status: z.string(),
  draft_revision: z.number(),
  published_version_id: z.string().nullable(),
  published_version_number: z.number().nullable(),
  draft_differs_from_published: z.boolean(),
  validation_status: z.string().nullable(),
  validated_current_draft: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Agent = z.infer<typeof agentSchema>;

const checkSchema = z.object({
  id: z.string(),
  section: z.string(),
  severity: z.enum(["blocked", "warning", "info"]),
  message: z.string(),
});
export const validationReportSchema = z
  .object({ status: z.string(), checks: z.array(checkSchema) })
  .passthrough();
export type ValidationReport = z.infer<typeof validationReportSchema>;

export const agentDetailSchema = agentSchema.extend({
  configuration: z.record(z.string(), z.unknown()),
  validation_report: validationReportSchema.nullable(),
  compiled_instructions: z.string(),
});
export type AgentDetail = z.infer<typeof agentDetailSchema>;

export const agentVersionSchema = z.object({
  id: z.string(),
  version_number: z.number(),
  published_at: z.string(),
  published_by: z.string().nullable(),
  validation_status: z.string(),
  change_count: z.number(),
  source_version_id: z.string().nullable(),
  current: z.boolean(),
});
export type AgentVersion = z.infer<typeof agentVersionSchema>;

export const agentDiffSchema = z.object({
  changed: z.array(z.object({ field: z.string(), from: z.unknown(), to: z.unknown() })),
  added: z.array(z.string()),
  removed: z.array(z.string()),
  count: z.number(),
});
export type AgentDiff = z.infer<typeof agentDiffSchema>;

export const agentVersionDetailSchema = agentVersionSchema.extend({
  configuration: z.record(z.string(), z.unknown()),
  validation_report: z.record(z.string(), z.unknown()),
  change_summary: agentDiffSchema,
});

export const agentCatalogSchema = z.object({
  languages: z.array(z.object({ code: z.string(), name: z.string(), status: z.string() })),
  tools: z.array(z.unknown()),
  tools_note: z.string(),
  handoff_actions: z.array(z.object({ key: z.string(), label: z.string(), note: z.string() })),
  data_field_types: z.array(z.string()),
  defaults: z.record(z.string(), z.unknown()),
});
export type AgentCatalog = z.infer<typeof agentCatalogSchema>;

export const agentPreviewSchema = z.object({
  system_prompt: z.string(),
  compiled_instructions: z.string(),
  user_turn: z.string(),
  evidence: z.array(
    z.object({
      title: z.string(),
      anchor: z.string().nullable(),
      priority: z.number().nullable(),
      stale: z.boolean(),
      text: z.string(),
    }),
  ),
  tools: z.array(z.unknown()),
  side_effects: z.string(),
  reply: z.string().nullable(),
  generated: z.boolean(),
  note: z.string().nullable(),
});
export type AgentPreview = z.infer<typeof agentPreviewSchema>;

// ------------------------------------------------------------------ Phase 11: voice studio

const rangeSchema = z.object({
  min: z.number(),
  max: z.number(),
  default: z.number(),
  step: z.number(),
  unit: z.string(),
  label: z.string(),
  help: z.string(),
});
export type CapabilityRange = z.infer<typeof rangeSchema>;

export const voiceModelCapsSchema = z.object({
  model_key: z.string(),
  display_name: z.string(),
  languages: z.array(z.string()),
  streaming: z.boolean(),
  runtime_compatible: z.boolean(),
  latency_class: z.string(),
  settings: z.record(z.string(), rangeSchema),
  gain: rangeSchema,
  output_formats: z.array(z.string()),
  pitch: z.boolean(),
  pronunciation: z.boolean(),
  notes: z.array(z.string()),
  runtime_default: z.boolean(),
});
export type VoiceModelCaps = z.infer<typeof voiceModelCapsSchema>;

export const voiceProviderSchema = z.object({
  key: z.string(),
  display_name: z.string(),
  configured: z.boolean(),
  verified: z.boolean(),
  secret_reference: z.string(),
  reason: z.string().nullable(),
  enabled: z.boolean(),
  allowed_models: z.array(z.string()),
  default_model: z.string().nullable(),
  platform_allowed_models: z.array(z.string()),
  catalog: z.object({
    refreshed_at: z.string().nullable(),
    ok: z.boolean().nullable(),
    error_code: z.string().nullable(),
    voice_count: z.number(),
    duration_ms: z.number().nullable(),
  }),
  models: z.array(voiceModelCapsSchema),
  transports: z.record(
    z.string(),
    z.object({ label: z.string(), formats: z.array(z.string()), streaming: z.boolean() }),
  ),
  output_formats: z.record(
    z.string(),
    z.object({
      key: z.string(),
      encoding: z.string(),
      sample_rate: z.number(),
      channels: z.number(),
      telephony: z.boolean(),
      preview: z.boolean(),
    }),
  ),
});
export type VoiceProvider = z.infer<typeof voiceProviderSchema>;

export const catalogVoiceSchema = z.object({
  voice_id: z.string(),
  name: z.string(),
  category: z.string(),
  description: z.string().nullable(),
  labels: z.record(z.string(), z.string()),
  languages: z.array(
    z.object({
      language: z.string(),
      locale: z.string().nullable(),
      accent: z.string().nullable(),
      model_id: z.string().nullable(),
    }),
  ),
  models: z.array(z.string()),
  has_sample: z.boolean(),
  provider: z.string(),
  status: z.string(),
  verified_at: z.string(),
  favorite: z.boolean(),
  // Self-hosted voices (KVL Local) carry their dataset licence and commercial-use flag.
  licence: z.string().optional(),
  commercial: z.boolean().optional(),
  source: z.string().optional(),
});
export type CatalogVoice = z.infer<typeof catalogVoiceSchema>;

export const voiceCatalogSchema = z.object({
  items: z.array(catalogVoiceSchema),
  total: z.number(),
  facets: z.object({
    languages: z.array(z.string()),
    genders: z.array(z.string()),
    accents: z.array(z.string()),
  }),
  refresh: z.object({
    configured: z.boolean(),
    reason: z.string().nullable(),
    refreshed_at: z.string().nullable(),
    ok: z.boolean().nullable(),
    error_code: z.string().nullable(),
    duration_ms: z.number().nullable(),
    ttl_s: z.number(),
  }),
  providers: z
    .record(
      z.string(),
      z
        .object({
          configured: z.boolean(),
          reason: z.string().nullable(),
          ok: z.boolean().nullable(),
        })
        .passthrough(),
    )
    .optional(),
  policy: z.string(),
});
export type VoiceCatalog = z.infer<typeof voiceCatalogSchema>;

export const previewUsageSchema = z.object({
  enabled: z.boolean(),
  used_24h: z.number(),
  failed_24h: z.number(),
  limit_24h: z.number(),
  remaining: z.number(),
  max_text_length: z.number(),
  retention_s: z.number(),
});
export type PreviewUsage = z.infer<typeof previewUsageSchema>;

export const voiceStudioOverviewSchema = z.object({
  catalog_voices: z.number(),
  profiles: z.record(z.string(), z.number()),
  profiles_needing_attention: z.number(),
  providers: z.array(voiceProviderSchema),
  preview: previewUsageSchema,
  recent: z.array(
    z.object({ id: z.string(), name: z.string(), status: z.string(), updated_at: z.string() }),
  ),
});
export type VoiceStudioOverview = z.infer<typeof voiceStudioOverviewSchema>;

export const voiceProfileSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  status: z.string(),
  draft_revision: z.number(),
  published_version_id: z.string().nullable(),
  published_version_number: z.number().nullable(),
  draft_differs_from_published: z.boolean(),
  validation_status: z.string().nullable(),
  validated_current_draft: z.boolean(),
  voice_name: z.string(),
  language: z.string(),
  model: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type VoiceProfile = z.infer<typeof voiceProfileSchema>;

export const voiceProfileDetailSchema = voiceProfileSchema.extend({
  configuration: z.record(z.string(), z.unknown()),
  validation_report: validationReportSchema.nullable(),
});
export type VoiceProfileDetail = z.infer<typeof voiceProfileDetailSchema>;

export const voiceProfileVersionSchema = agentVersionSchema.extend({
  voice_name: z.string(),
  language: z.string(),
});
export type VoiceProfileVersion = z.infer<typeof voiceProfileVersionSchema>;

export const voiceProfileVersionDetailSchema = voiceProfileVersionSchema.extend({
  configuration: z.record(z.string(), z.unknown()),
  capability_snapshot: z.record(z.string(), z.unknown()),
  validation_report: z.record(z.string(), z.unknown()),
  change_summary: agentDiffSchema,
});

export const bindableVoiceSchema = z.object({
  profile_id: z.string(),
  name: z.string(),
  version_id: z.string(),
  version_number: z.number(),
  voice_name: z.string(),
  language: z.string(),
  model: z.string(),
});
export type BindableVoice = z.infer<typeof bindableVoiceSchema>;

export const previewJobSchema = z.object({
  id: z.string(),
  voice_id: z.string(),
  model: z.string(),
  output: z.string(),
  characters: z.number(),
  status: z.string(),
  error_code: z.string().nullable(),
  duration_ms: z.number().nullable(),
  created_at: z.string(),
});

// ------------------------------------------------------------------ Phase 12: testing lab

const loose = z.record(z.string(), z.unknown());

export const testCapabilitiesSchema = z
  .object({
    text_simulation: z.object({
      available: z.boolean(),
      model_replies: z.boolean(),
      reason: z.string().nullable(),
    }),
    voice_input: z.object({
      available: z.boolean(),
      mode: z.string(),
      reason: z.string().nullable(),
    }),
    voice_output: z.object({
      available: z.boolean(),
      format: z.string(),
      reason: z.string().nullable(),
    }),
    not_supported: z.array(z.string()),
    calls: z.string(),
  })
  .passthrough();
export type TestCapabilities = z.infer<typeof testCapabilitiesSchema>;

export const testSessionRowSchema = z.object({
  id: z.string(),
  name: z.string(),
  mode: z.string(),
  status: z.string(),
  end_reason: z.string().nullable(),
  agent_name: z.string().nullable(),
  agent_source: z.string().nullable(),
  agent_version: z.number().nullable(),
  scenario: z.string().nullable().optional(),
  suite_run_id: z.string().nullable(),
  created_at: z.string(),
  ended_at: z.string().nullable(),
});
export type TestSessionRow = z.infer<typeof testSessionRowSchema>;

export const testTurnSchema = z.object({
  index: z.number(),
  speaker: z.enum(["caller", "agent", "system"]),
  kind: z.string(),
  content: z.string().nullable(),
  meta: loose,
  at: z.string(),
});
export type TestTurn = z.infer<typeof testTurnSchema>;

export const evalResultSchema = z.object({
  id: z.string(),
  category: z.string(),
  label: z.string(),
  outcome: z.enum(["pass", "fail", "review", "na"]),
  critical: z.boolean(),
  method: z.string(),
  evidence: z.array(loose),
  note: z.string(),
});
export const testEvaluationSchema = z.object({
  id: z.string(),
  rubric_version: z.string(),
  evaluator_type: z.string(),
  status: z.string(),
  effective_status: z.string(),
  score: z.number().nullable(),
  score_summary: loose,
  results: z.array(evalResultSchema),
  critical_failures: z.array(z.string()),
  override_status: z.string().nullable(),
  override_reason: z.string().nullable(),
  reviewed_at: z.string().nullable(),
  created_at: z.string(),
});
export type TestEvaluation = z.infer<typeof testEvaluationSchema>;

export const testSessionSchema = testSessionRowSchema.extend({
  snapshot: loose,
  metrics: loose,
  turns: z.array(testTurnSchema),
  evaluation: testEvaluationSchema.nullable(),
  script: z.object({ total: z.number(), next: z.number(), remaining: z.number() }),
  capabilities: testCapabilitiesSchema,
  retention_expires_at: z.string().nullable(),
});
export type TestSession = z.infer<typeof testSessionSchema>;

export const testEventSchema = z.object({
  seq: z.number(),
  type: z.string(),
  component: z.string(),
  status: z.string(),
  duration_ms: z.number().nullable(),
  turn: z.number().nullable(),
  meta: loose,
  correlation_id: z.string(),
  at: z.string(),
});
export type TestEvent = z.infer<typeof testEventSchema>;

export const testRetrievalSchema = z.object({
  turn: z.number(),
  query: z.string(),
  collections: z.array(z.string()),
  strategy: z.string(),
  status: z.string(),
  latency_ms: z.number().nullable(),
  results: z.array(loose),
});
export type TestRetrieval = z.infer<typeof testRetrievalSchema>;

export const testAnnotationSchema = z.object({
  id: z.string(),
  turn: z.number().nullable(),
  label: z.string(),
  note: z.string(),
  at: z.string(),
});

export const testAgentSchema = z.object({
  id: z.string(),
  name: z.string(),
  status: z.string(),
  draft_revision: z.number(),
  published_version_id: z.string().nullable(),
  voice_bound: z.boolean(),
  kb_collections: z.number(),
  versions: z.array(
    z.object({
      id: z.string(),
      version_number: z.number(),
      published_at: z.string(),
      current: z.boolean(),
    }),
  ),
});
export type TestAgent = z.infer<typeof testAgentSchema>;

export const testScenarioSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  category: z.string(),
  tags: z.array(z.string()),
  severity: z.string(),
  status: z.string(),
  version_number: z.number(),
  script_turns: z.number(),
  expectations: z.number(),
  updated_at: z.string(),
  config: loose.optional(),
  validation: validationReportSchema.optional(),
});
export type TestScenario = z.infer<typeof testScenarioSchema>;

export const testSuiteSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  status: z.string(),
  configuration: loose,
  cases: z.array(z.object({ scenario_id: z.string(), name: z.string(), order: z.number() })),
  updated_at: z.string(),
});
export type TestSuite = z.infer<typeof testSuiteSchema>;

export const testRunSchema = z.object({
  id: z.string(),
  suite_id: z.string(),
  suite: z.string(),
  status: z.string(),
  agent_version: z.number().nullable(),
  agent_id: z.string(),
  baseline_run_id: z.string().nullable(),
  summary: loose,
  cancel_requested: z.boolean(),
  created_at: z.string(),
  started_at: z.string().nullable(),
  ended_at: z.string().nullable(),
});
export type TestRun = z.infer<typeof testRunSchema>;

export const testRunDetailSchema = testRunSchema.extend({
  cases: z.array(
    z.object({
      id: z.string(),
      scenario_id: z.string(),
      scenario: z.string(),
      scenario_version: z.number().nullable(),
      status: z.string(),
      attempt: z.number(),
      session_id: z.string().nullable(),
      result: loose,
      error: z.string().nullable(),
      started_at: z.string().nullable(),
      ended_at: z.string().nullable(),
    }),
  ),
  live_summary: loose,
});
export type TestRunDetail = z.infer<typeof testRunDetailSchema>;

export const testCompareSchema = z.object({
  baseline: loose,
  candidate: loose,
  rows: z.array(
    z.object({
      scenario_id: z.string(),
      scenario: z.string(),
      baseline: z.string(),
      candidate: z.string(),
      baseline_score: z.number().nullable().optional(),
      candidate_score: z.number().nullable().optional(),
      baseline_critical: z.number(),
      candidate_critical: z.number(),
      change: z.string(),
    }),
  ),
  warnings: z.array(z.string()),
  sample_note: z.string(),
});
export type TestCompare = z.infer<typeof testCompareSchema>;

export const testOverviewSchema = z.object({
  window_days: z.number(),
  sessions: z.record(z.string(), z.number()),
  evaluations: z.record(z.string(), z.number()),
  critical_failures: z.number(),
  sessions_today: z.number(),
  daily_limit: z.number(),
  recent_sessions: z.array(testSessionRowSchema),
  recent_runs: z.array(testRunSchema),
  capabilities: testCapabilitiesSchema,
});
export type TestOverview = z.infer<typeof testOverviewSchema>;

export const testSettingsSchema = z.object({
  retention_days: z.number(),
  store_transcripts: z.boolean(),
  export_enabled: z.boolean(),
  weights: z.record(z.string(), z.number()),
  rubric_version: z.string(),
});
export type TestSettings = z.infer<typeof testSettingsSchema>;

// ------------------------------------------------------------------ Phase 13: campaigns

const campaignCheckSchema = z.object({
  id: z.string(),
  section: z.string(),
  severity: z.enum(["blocked", "warning", "info"]),
  message: z.string(),
});

export const campaignRowSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  campaign_type: z.string(),
  objective: z.string(),
  tags: z.array(z.string()),
  status: z.string(),
  revision: z.number(),
  owner_id: z.string().nullable(),
  agent_id: z.string().nullable().optional(),
  agent_version_id: z.string().nullable().optional(),
  agent_name: z.string().nullable().optional(),
  agent_version: z.number().nullable().optional(),
  audience_total: z.number().nullable(),
  audience_eligible: z.number().nullable(),
  timezone: z.string().nullable().optional(),
  start_date: z.string().nullable().optional(),
  validation_status: z.string().nullable().optional(),
  approved: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type CampaignRow = z.infer<typeof campaignRowSchema>;

export const executionStatusSchema = z.object({
  available: z.boolean(),
  phase: z.number(),
  reason: z.string(),
});

export const campaignDetailSchema = campaignRowSchema.extend({
  external_ref: z.string().nullable(),
  configuration: z.record(z.string(), z.unknown()),
  last_validation: z
    .object({ status: z.string(), checks: z.array(campaignCheckSchema) })
    .passthrough()
    .nullable(),
  current_version: z
    .object({ id: z.string(), version_number: z.number(), matches_configuration: z.boolean() })
    .nullable(),
  approved_version_id: z.string().nullable(),
  audience: z
    .object({
      snapshot_id: z.string(),
      version_number: z.number(),
      created_at: z.string(),
      summary: z.record(z.string(), z.unknown()),
      source: z.record(z.string(), z.unknown()),
      hash: z.string(),
    })
    .nullable(),
  allowed_actions: z.array(z.string()),
  editable: z.boolean(),
  safety: z.array(z.string()),
  execution: executionStatusSchema,
});
export type CampaignDetail = z.infer<typeof campaignDetailSchema>;

export const campaignOverviewSchema = z.object({
  total: z.number(),
  by_status: z.record(z.string(), z.number()),
  validation: z.record(z.string(), z.number()),
  audience: z.object({ eligible: z.number(), excluded: z.number() }),
  recent: z.array(
    z.object({
      campaign_id: z.string(),
      campaign: z.string(),
      action: z.string(),
      from: z.string().nullable(),
      to: z.string().nullable(),
      at: z.string(),
    }),
  ),
  execution: executionStatusSchema,
});
export type CampaignOverview = z.infer<typeof campaignOverviewSchema>;

export const audiencePageSchema = z.object({
  snapshot: z.string().nullable(),
  items: z.array(
    z.object({
      position: z.number(),
      lead_id: z.string().nullable(),
      first_name: z.string().nullable(),
      phone: z.string().nullable(),
      timezone: z.string().nullable(),
      consent: z.string().nullable(),
      eligibility: z.string(),
      reasons: z.array(z.object({ code: z.string(), text: z.string() })),
    }),
  ),
});
export type AudiencePage = z.infer<typeof audiencePageSchema>;

export const campaignActivitySchema = z.object({
  action: z.string(),
  from: z.string().nullable(),
  to: z.string().nullable(),
  actor_id: z.string().nullable(),
  meta: z.record(z.string(), z.unknown()),
  at: z.string(),
});
export const campaignApprovalSchema = z.object({
  decision: z.string(),
  version_id: z.string().nullable(),
  actor_id: z.string().nullable(),
  comment: z.string().nullable(),
  details: z.record(z.string(), z.unknown()),
  at: z.string(),
});
export const schedulePreviewSchema = z.object({
  campaign_timezone: z.string(),
  strategy: z.string(),
  calendar: z.array(
    z.object({
      date: z.string(),
      weekday: z.string(),
      allowed: z.boolean(),
      reason: z.string().nullable(),
    }),
  ),
  buckets: z.array(
    z.object({
      timezone: z.string(),
      eligible: z.number(),
      windows: z.array(z.object({ local: z.string(), in_campaign_tz: z.string() })),
    }),
  ),
  review: z.number(),
  note: z.string(),
});
export type SchedulePreview = z.infer<typeof schedulePreviewSchema>;

export const campaignTemplateSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  campaign_type: z.string(),
  configuration: z.record(z.string(), z.unknown()),
  tags: z.array(z.string()),
  version: z.number(),
  status: z.string(),
  updated_at: z.string(),
});
export type CampaignTemplate = z.infer<typeof campaignTemplateSchema>;

export const campaignPolicySchema = z.object({
  policy: z.object({
    require_approval: z.boolean(),
    approval_min_audience: z.number(),
    allow_self_approval: z.boolean(),
    test_evidence: z.string(),
    test_evidence_max_age_days: z.number(),
    unknown_timezone: z.string(),
    exclude_overlap: z.boolean(),
    earliest: z.string(),
    latest: z.string(),
  }),
  policy_version: z.number(),
});
export type CampaignPolicy = z.infer<typeof campaignPolicySchema>;

// ------------------------------------------------------------------ Phase 14: auto dialer

const execCheckSchema = z.object({
  key: z.string(),
  status: z.enum(["ok", "warning", "blocked", "info"]),
  message: z.string(),
});
export type ExecCheck = z.infer<typeof execCheckSchema>;

export const execRouteSchema = z
  .object({
    id: z.string(),
    name: z.string(),
    provider_key: z.string(),
    environment: z.string(),
    status: z.string(),
    enabled: z.boolean(),
    circuit: z.string(),
    capabilities: z.record(z.string(), z.boolean()),
    usable: z.boolean(),
    problems: z.array(z.string()),
    last_event_at: z.string().nullable().optional(),
    numbers: z
      .array(
        z.object({ id: z.string(), number: z.string().nullable(), label: z.string().nullable() }),
      )
      .optional(),
  })
  .passthrough();
export type ExecRoute = z.infer<typeof execRouteSchema>;

const engineStatusSchema = z
  .object({ ready: z.boolean(), reason: z.string().nullable() })
  .passthrough();

export const execLimitsSchema = z
  .object({
    max_concurrent_calls: z.number(),
    provider_max_concurrency: z.number(),
    dispatch_per_minute: z.number(),
    sandbox_destinations: z.array(z.string().nullable()),
    emergency_stop: z.boolean(),
    emergency_reason: z.string().nullable(),
    emergency_at: z.string().nullable(),
    version: z.number(),
    platform: z.object({ enabled: z.boolean(), stopped: z.boolean(), max_concurrency: z.number() }),
    live_runs: z
      .array(z.object({ id: z.string(), campaign_id: z.string(), status: z.string() }))
      .optional(),
  })
  .passthrough();
export type ExecLimits = z.infer<typeof execLimitsSchema>;

export const execPreviewSchema = z
  .object({
    campaign: z.object({ id: z.string(), name: z.string(), status: z.string(), type: z.string() }),
    checks: z.array(execCheckSchema),
    blocked: z.boolean(),
    modes: z.record(z.string(), z.string()),
    dry_run: z.literal(true),
    calls_placed: z.literal(0),
    version: z.object({ id: z.string(), number: z.number(), config_hash: z.string() }).optional(),
    schedule: z
      .object({
        timezone: z.string(),
        strategy: z.string(),
        days: z.array(z.string()),
        windows: z.array(z.string()),
        start_date: z.string().nullable(),
        end_date: z.string().nullable(),
      })
      .optional(),
    attempt_policy: z.record(z.string(), z.unknown()).optional(),
    audience: z
      .object({
        version: z.number(),
        total: z.number(),
        eligible: z.number(),
        excluded: z.number(),
        review: z.number(),
        eligible_now: z.number(),
        excluded_now: z.record(z.string(), z.number()),
        excluded_now_text: z.record(z.string(), z.string()),
        by_timezone: z.record(z.string(), z.number()),
      })
      .passthrough()
      .optional(),
    agent: z
      .object({
        name: z.string().nullable(),
        version: z.number(),
        voice: z.string().nullable(),
        voice_version: z.number().nullable(),
      })
      .passthrough()
      .optional(),
    route: execRouteSchema.nullable().optional(),
    limits: execLimitsSchema.nullable().optional(),
    runtime: engineStatusSchema,
    estimate: z.null(),
    estimate_note: z.string(),
  })
  .passthrough();
export type ExecPreview = z.infer<typeof execPreviewSchema>;

export const execRunSchema = z
  .object({
    id: z.string(),
    campaign_id: z.string(),
    status: z.string(),
    mode: z.string(),
    mode_label: z.string().nullable(),
    campaign_version: z.number().nullable(),
    agent: z.object({
      id: z.string(),
      name: z.string().nullable(),
      version: z.number().nullable(),
    }),
    provider: execRouteSchema.nullable(),
    caller_id: z.string().nullable(),
    max_concurrency: z.number(),
    active_call_policy: z.string(),
    deadline_at: z.string().nullable(),
    started_at: z.string().nullable(),
    paused_at: z.string().nullable(),
    pause_reason: z.string().nullable(),
    ended_at: z.string().nullable(),
    end_reason: z.string().nullable(),
    waiting_reason: z.string().nullable(),
    waiting_text: z.string().nullable(),
    waiting_detail: z.string().nullable(),
    last_tick_at: z.string().nullable(),
    updated_at: z.string().nullable(),
    controls: z.record(z.string(), z.boolean()),
  })
  .passthrough();
export type ExecRun = z.infer<typeof execRunSchema>;

export const execSummarySchema = z
  .object({
    contacts: z
      .object({
        total: z.number(),
        queued: z.number(),
        active: z.number(),
        excluded: z.number(),
        completed: z.number(),
        failed: z.number(),
        retry_pending: z.number(),
        cancelled: z.number(),
        expired: z.number(),
      })
      .passthrough(),
    attempts: z
      .object({
        created: z.number(),
        dispatched: z.number(),
        active: z.number(),
        unknown: z.number(),
        provider_confirmed: z.number(),
        opt_outs: z.number(),
        provider_errors: z.number(),
        runtime_errors: z.number(),
        outcomes: z.record(z.string(), z.number()),
      })
      .passthrough(),
    concurrency: z.object({ active: z.number(), max: z.number() }),
    limit_events: z.number(),
    elapsed_s: z.number(),
    definitions: z.record(z.string(), z.string()),
  })
  .passthrough();
export type ExecSummary = z.infer<typeof execSummarySchema>;

export const execConsoleSchema = z
  .object({
    campaign: z.object({
      id: z.string(),
      name: z.string(),
      status: z.string(),
      type: z.string(),
      approved: z.boolean(),
    }),
    server_time: z.string(),
    runtime: engineStatusSchema,
    limits: execLimitsSchema,
    run: execRunSchema.optional(),
    summary: execSummarySchema.optional(),
    usage: z.record(z.string(), z.tuple([z.number(), z.number()])).optional(),
    runs: z.array(
      z.object({
        id: z.string(),
        status: z.string(),
        mode: z.string(),
        started_at: z.string().nullable(),
        ended_at: z.string().nullable(),
      }),
    ),
  })
  .passthrough();
export type ExecConsole = z.infer<typeof execConsoleSchema>;

export const execEventSchema = z.object({
  id: z.string(),
  type: z.string(),
  level: z.string(),
  at: z.string(),
  job_id: z.string().nullable(),
  attempt_id: z.string().nullable(),
  actor: z.string().nullable(),
  data: z.record(z.string(), z.unknown()),
});
export type ExecEvent = z.infer<typeof execEventSchema>;

export const execJobSchema = z
  .object({
    id: z.string(),
    first_name: z.string().nullable(),
    phone: z.string().nullable(),
    timezone: z.string().nullable(),
    status: z.string(),
    attempt_count: z.number(),
    next_eligible_at: z.string().nullable(),
    exclusion_reason: z.string().nullable(),
    exclusion_text: z.string().nullable(),
    waiting_reason: z.string().nullable(),
    last_outcome: z.string().nullable(),
    last_outcome_text: z.string().nullable(),
    updated_at: z.string(),
  })
  .passthrough();
export type ExecJob = z.infer<typeof execJobSchema>;

export const execAttemptSchema = z
  .object({
    id: z.string(),
    job_id: z.string(),
    attempt_number: z.number(),
    contact: z
      .object({ first_name: z.string().nullable(), phone: z.string().nullable() })
      .passthrough(),
    status: z.string(),
    outcome: z.string().nullable(),
    outcome_text: z.string().nullable(),
    safe_error_code: z.string().nullable(),
    safe_error_message: z.string().nullable(),
    call_id: z.string().nullable(),
    provider_call_ref: z.string().nullable(),
    voice_session_id: z.string().nullable(),
    started_at: z.string().nullable(),
    answered_at: z.string().nullable(),
    ended_at: z.string().nullable(),
    duration_ms: z.number().nullable(),
    retry_decision: z.record(z.string(), z.unknown()).nullable(),
    updated_at: z.string().nullable(),
  })
  .passthrough();
export type ExecAttempt = z.infer<typeof execAttemptSchema>;

// ------------------------------------------------------------------ own-voice studio (ADR-1103)

export const voiceCloneRecordingSchema = z.object({
  line_id: z.string(),
  duration_ms: z.number(),
  peak_dbfs: z.number(),
  rms_dbfs: z.number(),
  noise_dbfs: z.number(),
  snr_db: z.number(),
  clipped_pct: z.number(),
  verdict: z.enum(["pass", "warn", "fail"]),
  issues: z.array(z.string()),
  attempts: z.number(),
  updated_at: z.string(),
});
export type VoiceCloneRecording = z.infer<typeof voiceCloneRecordingSchema>;

export const voiceCloneProgressSchema = z.object({
  total_lines: z.number(),
  recorded: z.number(),
  usable: z.number(),
  failed: z.number(),
  usable_minutes: z.number(),
  min_lines_for_training: z.number(),
  ready_for_training: z.boolean(),
});

export const voiceCloneProjectSchema = z.object({
  id: z.string(),
  name: z.string(),
  language: z.string(),
  status: z.enum(["consent_pending", "recording", "revoked"]),
  script_version: z.string(),
  is_speaker: z.boolean(),
  created_at: z.string(),
  revoked_at: z.string().nullable(),
  consent: z
    .object({
      speaker_name: z.string(),
      recorded_at: z.string(),
      verification: z.string(),
      duration_ms: z.number(),
    })
    .nullable(),
  progress: voiceCloneProgressSchema,
  model: z
    .object({
      voice_id: z.string(),
      uploaded_at: z.string().nullable(),
      base: z.string().nullable().optional(),
      epoch: z.number().nullable().optional(),
      audio_minutes: z.number().nullable().optional(),
      commercial: z.boolean(),
      licence: z.string(),
    })
    .passthrough()
    .nullable()
    .optional(),
  consent_code: z.string().nullable().optional(),
  lines: z
    .array(
      z.object({
        id: z.string(),
        text: z.string(),
        recording: voiceCloneRecordingSchema.nullable(),
      }),
    )
    .optional(),
});
export type VoiceCloneProject = z.infer<typeof voiceCloneProjectSchema>;

// ---- Phase 15: human call center ----

export const ccCapabilitySchema = z.object({
  supported: z.boolean(),
  reason: z.string().nullable(),
});
export type CcCapability = z.infer<typeof ccCapabilitySchema>;
const ccCaps = z.record(z.string(), ccCapabilitySchema);

export const ccPresenceSchema = z
  .object({
    status: z.string(),
    reason: z.string().nullable(),
    version: z.number(),
    since: z.string().nullable(),
    wrap_up_until: z.string().nullable().optional(),
    current_call_id: z.string().nullable(),
  })
  .passthrough();
export type CcPresence = z.infer<typeof ccPresenceSchema>;

const ccLead = z
  .object({
    id: z.string(),
    name: z.string().nullable(),
    company: z.string().nullable(),
    status: z.string().nullable().optional(),
    do_not_contact: z.boolean(),
    tags: z.array(z.object({ name: z.string() }).passthrough()).optional(),
    next_action_note: z.string().nullable().optional(),
  })
  .passthrough();
const ccCaller = z.object({ number: z.string().nullable(), lead: ccLead.nullable() });
export type CcCaller = z.infer<typeof ccCaller>;

export const ccQueueSchema = z
  .object({
    id: z.string(),
    team_id: z.string(),
    name: z.string(),
    strategy: z.string(),
    skills: z.array(z.string()),
    direct_user_id: z.string().nullable(),
    priority: z.number(),
    max_wait_s: z.number(),
    max_size: z.number(),
    overflow_queue_id: z.string().nullable(),
    business_hours: z
      .object({
        timezone: z.string(),
        days: z.array(z.string()),
        start: z.string(),
        end: z.string(),
      })
      .or(z.object({}).strict()),
    greeting: z.string(),
    closed_message: z.string(),
    script: z.string(),
    number_ids: z.array(z.string()),
    recording: z.string().optional(),
    paused: z.boolean(),
    enabled: z.boolean(),
    waiting: z.number().optional(),
    longest_wait_s: z.number().optional(),
    open_now: z.boolean().optional(),
  })
  .passthrough();
export type CcQueue = z.infer<typeof ccQueueSchema>;

export const ccRoomSchema = z.object({
  status: z.string(),
  customer_held: z.boolean(),
  recording: z.boolean(),
  consulting: z.boolean(),
  my_muted: z.boolean(),
  my_line: z.string().nullable(),
  participants: z.array(
    z.object({
      role: z.string(),
      name: z.string().nullable(),
      status: z.string(),
      muted: z.boolean(),
      held: z.boolean(),
      monitor_mode: z.string().nullable(),
      is_me: z.boolean(),
    }),
  ),
});
export type CcRoom = z.infer<typeof ccRoomSchema>;

export const ccRecordingSchema = z.object({
  id: z.string(),
  status: z.string(),
  duration_s: z.number().nullable(),
  created_at: z.string(),
  expires_at: z.string().nullable(),
  can_download: z.boolean(),
});
export type CcRecording = z.infer<typeof ccRecordingSchema>;

export const ccWorkspaceSchema = z.object({
  presence: ccPresenceSchema,
  offers: z.array(
    z.object({
      entry_id: z.string(),
      queue: z.string(),
      wait_s: z.number(),
      expires_at: z.string().nullable(),
      caller: ccCaller,
      transfers: z.number(),
    }),
  ),
  current: z
    .object({
      call_id: z.string(),
      direction: z.string(),
      channel: z.string(),
      status: z.string(),
      answered_at: z.string().nullable(),
      ended_at: z.string().nullable(),
      duration_seconds: z.number().nullable(),
      queue: z.string().nullable(),
      script: z.string(),
      caller: ccCaller,
      wrapped_up: z.boolean(),
      capabilities: ccCaps,
      room: ccRoomSchema.nullable().optional(),
    })
    .nullable(),
  queues: z.array(ccQueueSchema),
  member_of_team: z.boolean(),
  channel: z
    .object({ kind: z.string(), identity: z.string().optional(), phone: z.string().optional() })
    .nullable(),
  settings: z.object({
    wrap_up_s: z.number(),
    offer_timeout_s: z.number(),
    recording_policy: z.string(),
  }),
  capabilities: ccCaps,
  cursor: z.number(),
});
export type CcWorkspace = z.infer<typeof ccWorkspaceSchema>;

export const ccEventsSchema = z.object({
  cursor: z.number(),
  events: z.array(
    z.object({
      id: z.number(),
      type: z.string(),
      at: z.string(),
      payload: z.record(z.string(), z.unknown()),
    }),
  ),
});

export const ccDispositionSchema = z.object({
  id: z.string(),
  code: z.string(),
  label: z.string(),
  category: z.string(),
  requires_note: z.boolean(),
  requires_follow_up: z.boolean(),
  terminal_for_campaign: z.boolean(),
  enabled: z.boolean(),
  position: z.number(),
});
export type CcDisposition = z.infer<typeof ccDispositionSchema>;

export const ccTeamSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  enabled: z.boolean(),
  members: z.array(
    z.object({
      id: z.string(),
      user_id: z.string(),
      name: z.string(),
      role: z.string(),
      skills: z.array(z.string()),
      enabled: z.boolean(),
    }),
  ),
});
export type CcTeam = z.infer<typeof ccTeamSchema>;

export const ccSupervisorSchema = z.object({
  agents: z.array(
    z
      .object({
        user_id: z.string(),
        name: z.string(),
        teams: z.array(z.string()),
        skills: z.array(z.string()),
        status: z.string(),
        reason: z.string().nullable(),
        status_for_s: z.number().nullable(),
        current_call_id: z.string().nullable(),
      })
      .passthrough(),
  ),
  waiting: z.array(
    z.object({
      entry_id: z.string(),
      queue: z.string(),
      status: z.string(),
      wait_s: z.number(),
      offered_to: z.string().nullable(),
    }),
  ),
  active_calls: z.array(
    z.object({
      call_id: z.string(),
      agent: z.string(),
      direction: z.string(),
      status: z.string(),
      talk_s: z.number().nullable(),
      in_room: z.boolean().optional(),
      my_monitor_mode: z.string().nullable().optional(),
    }),
  ),
  today: z.object({ offered_calls: z.number(), by_status: z.record(z.string(), z.number()) }),
  providers: z.array(
    z
      .object({
        id: z.string(),
        name: z.string(),
        status: z.string(),
        enabled: z.boolean(),
        last_event_at: z.string().nullable(),
      })
      .passthrough(),
  ),
  alerts: z.array(z.object({ level: z.string(), message: z.string() })),
  queues: z.array(ccQueueSchema),
  generated_at: z.string(),
  cursor: z.number(),
  monitoring_enabled: z.boolean().optional(),
});
export type CcSupervisor = z.infer<typeof ccSupervisorSchema>;

export const ccHistorySchema = z.object({
  items: z.array(
    z.object({
      call_id: z.string(),
      created_at: z.string(),
      direction: z.string(),
      channel: z.string(),
      status: z.string(),
      duration_seconds: z.number().nullable(),
      agent: z.string().nullable(),
      queue: z.string().nullable(),
      queue_outcome: z.string().nullable(),
      wait_s: z.number().nullable(),
      disposition: z.string().nullable(),
      notes: z.string().nullable(),
      number: z.string().nullable(),
      lead_name: z.string().nullable(),
      recordings: z.number().optional(),
    }),
  ),
});
export type CcHistoryItem = z.infer<typeof ccHistorySchema>["items"][number];

export const ccFollowUpsSchema = z.object({
  items: z.array(
    z.object({
      id: z.string(),
      call_id: z.string(),
      lead_id: z.string().nullable(),
      lead_name: z.string().nullable(),
      follow_up_at: z.string(),
      timezone: z.string(),
      note: z.string().nullable(),
      status: z.string(),
      overdue: z.boolean(),
    }),
  ),
});
export type CcFollowUp = z.infer<typeof ccFollowUpsSchema>["items"][number];

export const ccSettingsSchema = z.object({
  wrap_up_s: z.number(),
  auto_available_after_wrap_up: z.boolean(),
  offer_timeout_s: z.number(),
  recording_policy: z.string(),
  recording_disclosure: z.string().nullable().optional(),
  recording_retention_days: z.number().optional(),
  monitoring_enabled: z.boolean().optional(),
  version: z.number(),
});
export type CcSettings = z.infer<typeof ccSettingsSchema>;

export const ccAssistSchema = z.object({
  label: z.string(),
  script: z.string(),
  mode: z.string(),
  degraded_reason: z.string().nullable(),
  passages: z.array(z.object({ title: z.string(), collection: z.string(), text: z.string() })),
});
export type CcAssist = z.infer<typeof ccAssistSchema>;

// ---- Phase 16: call intelligence ----

const intelCount = z.object({ label: z.string(), calls: z.number() });
export const intelOverviewSchema = z.object({
  window_days: z.number(),
  since: z.string(),
  eligible_calls: z.number(),
  processed_calls: z.number(),
  backlog: z.number(),
  failed: z.number(),
  transcription_pending: z.number(),
  not_started: z.number(),
  status_counts: z.record(z.string(), z.number()),
  summary_rate: z.number().nullable(),
  latency_s: z.object({ p50: z.number().nullable(), p90: z.number().nullable(), jobs: z.number() }),
  quality_human: z.object({
    reviews: z.number(),
    mean: z.number().nullable(),
    distribution: z.array(z.object({ range: z.string(), calls: z.number() })),
  }),
  quality_ai_drafts: z.object({
    drafts: z.number(),
    distribution: z.array(z.object({ range: z.string(), calls: z.number() })),
  }),
  review_required: z.number(),
  dispositions: z.array(z.object({ code: z.string(), calls: z.number() })),
  topics: z.array(intelCount),
  intents: z.array(intelCount),
  objections: z.array(intelCount),
  definitions: z.record(z.string(), z.string()),
});
export type IntelOverview = z.infer<typeof intelOverviewSchema>;

export const intelCallRowSchema = z.object({
  call_id: z.string(),
  ended_at: z.string().nullable(),
  direction: z.string(),
  channel: z.string(),
  status: z.string(),
  duration_seconds: z.number().nullable(),
  agent: z.string().nullable(),
  contact: z.string().nullable(),
  number: z.string().nullable(),
  disposition: z.string().nullable(),
  processing: z.string().nullable(),
  score: z.number().nullable(),
  labels: z.array(z.string()),
  signal: z.string().nullable(),
});
export type IntelCallRow = z.infer<typeof intelCallRowSchema>;
export const intelCallsSchema = z.object({
  items: z.array(intelCallRowSchema),
  total: z.number(),
  offset: z.number(),
  limit: z.number(),
});

export const intelJobSchema = z
  .object({
    id: z.string(),
    status: z.string(),
    stage: z.string(),
    job_type: z.string(),
    attempts: z.number(),
    max_attempts: z.number(),
    error_code: z.string().nullable(),
    error: z.string().nullable(),
    stage_log: z.record(z.string(), z.string()),
    created_at: z.string(),
    completed_at: z.string().nullable(),
    processing_version: z.string(),
    call_id: z.string(),
  })
  .passthrough();
export type IntelJob = z.infer<typeof intelJobSchema>;

const intelResult = z
  .object({
    id: z.string(),
    version: z.number(),
    status: z.string(),
    model: z.string().nullable(),
    configuration_version: z.string(),
    created_at: z.string(),
    data: z.record(z.string(), z.unknown()),
    evidence: z.array(z.unknown()),
  })
  .nullable();
export type IntelResult = z.infer<typeof intelResult>;

export const intelReviewSchema = z.object({
  id: z.string(),
  call_id: z.string(),
  scorecard: z.object({
    id: z.string(),
    name: z.string(),
    version: z.number(),
    pass_threshold: z.number().nullable(),
  }),
  criteria: z.array(
    z.object({
      code: z.string(),
      label: z.string(),
      description: z.string(),
      weight: z.number(),
      score_type: z.string(),
      scale_max: z.number(),
      required: z.boolean(),
      evidence_required: z.boolean(),
      na_allowed: z.boolean(),
    }),
  ),
  status: z.string(),
  agent: z.string().nullable(),
  reviewer: z.string().nullable(),
  ai_overall: z.number().nullable(),
  ai_model: z.string().nullable(),
  overall_score: z.number().nullable(),
  passed: z.boolean().nullable(),
  comments: z.string().nullable(),
  submitted_at: z.string().nullable(),
  revision: z.number(),
  ai_items: z.array(z.record(z.string(), z.unknown())),
  human_items: z.array(z.record(z.string(), z.unknown())),
  updated_at: z.string(),
});
export type IntelReview = z.infer<typeof intelReviewSchema>;

export const intelDetailSchema = z.object({
  call: z
    .object({
      id: z.string(),
      direction: z.string(),
      channel: z.string(),
      status: z.string(),
      ended_at: z.string().nullable(),
      duration_seconds: z.number().nullable(),
      agent: z.string().nullable(),
      number: z.string().nullable(),
      queue: z.string().nullable(),
      campaign: z.object({ id: z.string(), name: z.string() }).nullable(),
      disposition: z.string().nullable(),
      wrap_up_notes: z.string().nullable(),
      recordings: z.number(),
    })
    .passthrough(),
  contact: z
    .object({
      id: z.string(),
      name: z.string().nullable(),
      status: z.string(),
      do_not_contact: z.boolean(),
    })
    .nullable(),
  job: intelJobSchema.nullable(),
  transcript: z
    .object({
      id: z.string(),
      source: z.string(),
      version: z.number(),
      language: z.string().nullable(),
      status: z.string(),
      provider: z.string().nullable(),
      metadata: z.record(z.string(), z.unknown()),
      redaction_version: z.string().nullable(),
      available: z.boolean(),
    })
    .nullable(),
  summary: intelResult,
  summary_correction: z
    .object({
      text: z.unknown(),
      by: z.string().nullable(),
      at: z.string(),
      reason: z.string().nullable(),
    })
    .nullable(),
  signals: intelResult,
  labels: z.array(
    z.object({
      id: z.string(),
      category_id: z.string(),
      type: z.string(),
      code: z.string(),
      label: z.string(),
      source: z.string(),
      evidence: z.array(z.string()),
      confidence: z.record(z.string(), z.unknown()),
      review_status: z.string(),
    }),
  ),
  reviews: z.array(intelReviewSchema),
  feedback: z.array(
    z.object({
      id: z.string(),
      type: z.string(),
      original: z.unknown(),
      corrected: z.unknown(),
      reason: z.string().nullable(),
      by: z.string().nullable(),
      at: z.string(),
      model: z.string().nullable(),
    }),
  ),
  permissions: z.object({
    process: z.boolean(),
    review: z.boolean(),
    transcript: z.boolean(),
    unredacted: z.boolean(),
  }),
});
export type IntelDetail = z.infer<typeof intelDetailSchema>;

export const intelTranscriptSchema = z.object({
  id: z.string(),
  version: z.number(),
  source: z.string(),
  unredacted: z.boolean(),
  segments: z.array(
    z.object({
      id: z.string(),
      index: z.number(),
      speaker: z.string(),
      start_ms: z.number().nullable(),
      end_ms: z.number().nullable(),
      text: z.string(),
      confidence: z.number().nullable().optional(),
    }),
  ),
});
export type IntelTranscript = z.infer<typeof intelTranscriptSchema>;

export const intelSearchSchema = z.object({
  query: z.string(),
  phrase: z.boolean(),
  items: z.array(
    z.object({
      kind: z.string(),
      call_id: z.string(),
      snippet: z.string(),
      rank: z.number(),
      segment_index: z.number().optional(),
      speaker: z.string().optional(),
    }),
  ),
  took_ms: z.number(),
  note: z.string(),
});
export type IntelSearch = z.infer<typeof intelSearchSchema>;

export const intelCategorySchema = z.object({
  id: z.string(),
  category_type: z.string(),
  code: z.string(),
  label: z.string(),
  description: z.string().nullable(),
  keywords: z.array(z.string()),
  parent_id: z.string().nullable(),
  enabled: z.boolean(),
  version: z.number(),
});
export type IntelCategory = z.infer<typeof intelCategorySchema>;

export const intelScorecardSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  version: z.number(),
  scope: z.record(z.string(), z.unknown()),
  pass_threshold: z.number(),
  ai_drafts: z.boolean(),
  enabled: z.boolean(),
  criteria: z.array(
    z.object({
      id: z.string(),
      code: z.string(),
      label: z.string(),
      description: z.string(),
      weight: z.number(),
      score_type: z.string(),
      scale_max: z.number(),
      required: z.boolean(),
      evidence_required: z.boolean(),
      na_allowed: z.boolean(),
    }),
  ),
});
export type IntelScorecard = z.infer<typeof intelScorecardSchema>;

export const intelCoachingSchema = z.object({
  window_days: z.number(),
  reviews: z.number(),
  min_cohort: z.number(),
  suppressed: z.boolean(),
  criteria: z.array(
    z
      .object({
        code: z.string(),
        label: z.string(),
        scored: z.number(),
        met: z.number(),
        met_rate: z.number(),
      })
      .passthrough(),
  ),
  suggestions: z.array(
    z.object({ type: z.string(), text: z.string(), evidence_calls: z.array(z.string()) }),
  ),
  objections: z.array(intelCount),
  topics: z.array(intelCount),
  documentation_gaps: z.object({ calls: z.number(), without_outcome: z.number() }).nullable(),
  note: z.string(),
});
export type IntelCoaching = z.infer<typeof intelCoachingSchema>;

export const intelSettingsSchema = z.object({
  auto_process: z.boolean(),
  ai_enabled: z.boolean(),
  ai_model: z.string(),
  sentiment_enabled: z.boolean(),
  transcription_enabled: z.boolean(),
  redact_phone: z.boolean(),
  redact_email: z.boolean(),
  redact_payment: z.boolean(),
  redact_gov_id: z.boolean(),
  custom_patterns: z.array(z.object({ label: z.string(), pattern: z.string() })),
  store_original: z.boolean(),
  min_cohort: z.number(),
  retention_days: z.number(),
  version: z.number(),
  ai_configured: z.boolean(),
  transcription_configured: z.boolean(),
  processing_version: z.string(),
  redaction_version: z.string(),
});
export type IntelSettings = z.infer<typeof intelSettingsSchema>;

// ---- Phase 17: workflow automation ----

export const wfSummarySchema = z
  .object({
    id: z.string(),
    name: z.string(),
    description: z.string().nullable(),
    status: z.string(),
    category: z.string(),
    owner: z.string().nullable(),
    draft_revision: z.number(),
    trigger: z.string().nullable().optional(),
    published_version: z
      .object({
        id: z.string(),
        number: z.number(),
        published_at: z.string(),
        trigger_type: z.string(),
        trigger_event: z.string().nullable(),
      })
      .nullable(),
    last_run_at: z.string().nullable(),
    runs_7d: z.record(z.string(), z.number()),
    updated_at: z.string(),
  })
  .passthrough();
export type WfSummary = z.infer<typeof wfSummarySchema>;

export type WfNode = {
  key: string;
  type: string;
  label?: string;
  next?: Record<string, string | undefined>;
  condition?: Record<string, unknown>;
  branches?: { label?: string; condition?: Record<string, unknown>; to?: string }[];
  action?: string;
  config?: Record<string, unknown>;
  minutes?: number;
  title?: string;
  details?: string;
  expires_hours?: number;
  event?: string;
  timeout_minutes?: number;
};
export type WfDefinition = {
  trigger: {
    type: string;
    event?: string;
    filter?: Record<string, unknown> | null;
    schedule?: Record<string, unknown>;
  };
  start: string;
  nodes: WfNode[];
};

export const wfDetailSchema = wfSummarySchema.extend({
  draft: z.record(z.string(), z.unknown()),
  validation: z.object({
    errors: z.array(z.string()),
    warnings: z.array(z.string()),
    sensitive: z.array(z.string()),
  }),
  versions: z.array(
    z.object({
      id: z.string(),
      number: z.number(),
      published_at: z.string(),
      published_by: z.string().nullable(),
    }),
  ),
  webhook: z
    .object({
      token_hint: z.string(),
      enabled: z.boolean(),
      rotated_at: z.string().nullable(),
      last_received_at: z.string().nullable(),
    })
    .nullable(),
  schedule: z
    .object({
      next_run_at: z.string().nullable(),
      last_run_at: z.string().nullable(),
      enabled: z.boolean(),
    })
    .nullable(),
});
export type WfDetail = z.infer<typeof wfDetailSchema>;

export const wfCatalogSchema = z.object({
  triggers: z.array(
    z.object({
      event: z.string(),
      label: z.string(),
      module: z.string(),
      fields: z.array(z.string()),
    }),
  ),
  actions: z.array(
    z
      .object({
        key: z.string(),
        label: z.string(),
        category: z.string(),
        needs: z.string().nullable(),
        sensitive: z.boolean(),
        config: z.record(z.string(), z.string()),
      })
      .passthrough(),
  ),
  operators: z.array(z.string()),
  not_offered: z.array(z.string()),
});
export type WfCatalog = z.infer<typeof wfCatalogSchema>;

export const wfExecutionSchema = z
  .object({
    id: z.string(),
    workflow: z.object({ id: z.string(), name: z.string() }),
    version: z.number().nullable(),
    status: z.string(),
    source: z.string(),
    current_node: z.string().nullable(),
    wait_reason: z.string().nullable(),
    next_run_at: z.string().nullable(),
    started_at: z.string().nullable(),
    finished_at: z.string().nullable(),
    created_at: z.string(),
    failure_code: z.string().nullable(),
    failure_summary: z.string().nullable(),
    correlation_id: z.string(),
    steps: z
      .array(
        z
          .object({
            node_key: z.string(),
            node_type: z.string(),
            status: z.string(),
            attempts: z.number(),
            decision: z.string().nullable(),
            output: z.record(z.string(), z.unknown()),
            error_code: z.string().nullable(),
            error: z.string().nullable(),
            started_at: z.string(),
            finished_at: z.string().nullable(),
          })
          .passthrough(),
      )
      .optional(),
  })
  .passthrough();
export type WfExecution = z.infer<typeof wfExecutionSchema>;

export const wfApprovalSchema = z
  .object({
    id: z.string(),
    title: z.string(),
    details: z.string().nullable(),
    status: z.string(),
    expires_at: z.string(),
    created_at: z.string(),
    workflow: z.string(),
    approver: z.string().nullable(),
    decided_by: z.string().nullable(),
    reason: z.string().nullable(),
    can_decide: z.boolean(),
  })
  .passthrough();
export type WfApproval = z.infer<typeof wfApprovalSchema>;

export const wfMetricsSchema = z.object({
  window_days: z.number(),
  by_status: z.record(z.string(), z.number()),
  success_rate: z.number().nullable(),
  avg_duration_s: z.number().nullable(),
  retries: z.number(),
  failures: z.array(z.object({ code: z.string().nullable(), count: z.number() })),
  pending_approvals: z.number(),
  definitions: z.record(z.string(), z.string()),
});
export type WfMetrics = z.infer<typeof wfMetricsSchema>;

export const notificationsSchema = z.object({
  unread: z.number(),
  items: z.array(
    z.object({
      id: z.string(),
      title: z.string(),
      body: z.string().nullable(),
      link: z.string().nullable(),
      source: z.string(),
      read_at: z.string().nullable(),
      created_at: z.string(),
    }),
  ),
});
export type Notifications = z.infer<typeof notificationsSchema>;

// ---- Phase 18: analytics & reports ----

export const anMetricDefSchema = z.object({
  key: z.string(),
  label: z.string(),
  unit: z.string(),
  description: z.string(),
  formula: z.string(),
  nulls: z.string(),
});
export type AnMetricDef = z.infer<typeof anMetricDefSchema>;
export const anResultSchema = z.object({
  rows: z.array(z.record(z.string(), z.unknown())),
  previous: z.record(z.string(), z.unknown()).nullable(),
  metrics: z.array(anMetricDefSchema),
  window: z.object({ from: z.string(), to: z.string(), timezone: z.string(), days: z.number() }),
  computed_at: z.string(),
  query_ms: z.number(),
  freshness: z.string(),
  metric_version: z.number(),
});
export type AnResult = z.infer<typeof anResultSchema>;
export const anDashboardSchema = z.object({
  kpis: anResultSchema,
  trend: anResultSchema,
  outcomes: anResultSchema,
  ai_vs_human: anResultSchema,
  funnel: anResultSchema,
  crm: anResultSchema,
  callcenter: anResultSchema,
  campaigns: anResultSchema,
  workflows: anResultSchema,
  intelligence: anResultSchema,
  reviews: anResultSchema,
  freshness: z.object({
    last_call_at: z.string().nullable(),
    computed_at: z.string(),
    mode: z.string(),
  }),
  data_quality_open: z.number(),
});
export type AnDashboard = z.infer<typeof anDashboardSchema>;
export const anCatalogSchema = z.object({
  domains: z.array(
    z.object({
      key: z.string(),
      label: z.string(),
      dimensions: z.array(z.string()),
      filters: z.array(z.string()),
      metrics: z.array(anMetricDefSchema.passthrough()),
    }),
  ),
  templates: z.array(
    z.object({
      key: z.string(),
      name: z.string(),
      domain: z.string(),
      metrics: z.array(z.string()),
      dimension: z.string().nullable(),
    }),
  ),
  version: z.number(),
});
export type AnCatalog = z.infer<typeof anCatalogSchema>;
export const anReportSchema = z.object({
  id: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  folder: z.string().nullable(),
  definition: z.record(z.string(), z.unknown()),
  visibility: z.string(),
  version: z.number(),
  owner: z.string().nullable(),
  owner_user_id: z.string().nullable(),
  updated_at: z.string(),
});
export type AnReport = z.infer<typeof anReportSchema>;
export const anDqSchema = z.object({
  checks: z.array(z.string()),
  items: z.array(
    z.object({
      id: z.string(),
      check: z.string(),
      title: z.string(),
      severity: z.string(),
      source_module: z.string(),
      affected_metric: z.string().nullable(),
      count: z.number(),
      status: z.string(),
      detected_at: z.string(),
      resolved_at: z.string().nullable(),
    }),
  ),
});
export type AnDq = z.infer<typeof anDqSchema>;

// ---------------------------------------------------------------- Phase 19 billing (ADR-1901)
export const billPlanSchema = z.object({
  plan_id: z.string(),
  code: z.string(),
  name: z.string(),
  description: z.string().nullable(),
  public: z.boolean(),
  version_id: z.string(),
  version: z.number(),
  currency: z.string(),
  interval: z.string(),
  base_price_minor: z.number(),
  price_label: z.string(),
  trial_days: z.number(),
  entitlements: z.record(z.string(), z.record(z.string(), z.unknown())),
  meters: z.record(z.string(), z.record(z.string(), z.unknown())),
  current: z.boolean().optional(),
});
export type BillPlan = z.infer<typeof billPlanSchema>;
export const billInvoiceSchema = z.object({
  id: z.string(),
  number: z.string(),
  kind: z.string(),
  status: z.string(),
  currency: z.string(),
  period_start: z.string(),
  period_end: z.string(),
  subtotal_minor: z.number(),
  credits_minor: z.number(),
  tax_minor: z.number(),
  tax_label: z.string().nullable(),
  total_minor: z.number(),
  total_label: z.string(),
  due_at: z.string(),
  finalized_at: z.string(),
  paid_at: z.string().nullable(),
});
export type BillInvoice = z.infer<typeof billInvoiceSchema>;
export const billInvoiceDetailSchema = billInvoiceSchema.extend({
  snapshot: z.record(z.string(), z.unknown()),
  lines: z.array(
    z.object({
      kind: z.string(),
      description: z.string(),
      meter_key: z.string().nullable(),
      quantity: z.number(),
      unit: z.string(),
      included: z.number(),
      unit_price_minor: z.number(),
      amount_minor: z.number(),
    }),
  ),
  payments: z.array(
    z.object({
      provider: z.string(),
      amount_minor: z.number(),
      status: z.string(),
      failure_reason: z.string().nullable(),
      created_at: z.string(),
    }),
  ),
  pay_instructions: z.string().nullable(),
});
export type BillInvoiceDetail = z.infer<typeof billInvoiceDetailSchema>;
export const billUsageSchema = z.object({
  meter: z.string(),
  label: z.string(),
  unit: z.string(),
  definition: z.string(),
  used: z.number(),
  included: z.number().nullable(),
  remaining: z.number().nullable(),
  policy: z.string(),
  unit_price_minor: z.number(),
  overage: z.number(),
  overage_minor: z.number(),
  percent: z.number().nullable(),
});
export type BillUsage = z.infer<typeof billUsageSchema>;
const billProvidersSchema = z.record(
  z.string(),
  z.object({ available: z.boolean(), detail: z.string() }),
);
export const billProfileSchema = z.object({
  legal_name: z.string().nullable(),
  billing_email: z.string().nullable(),
  address: z.record(z.string(), z.string()),
  tax_id: z.string().nullable(),
  provider: z.string(),
});
export type BillProfile = z.infer<typeof billProfileSchema>;
export const billOverviewSchema = z.object({
  subscription: z
    .object({
      id: z.string(),
      status: z.string(),
      restricted: z.boolean(),
      reason: z.string().nullable(),
      period_start: z.string(),
      period_end: z.string(),
      trial_end: z.string().nullable(),
      grace_until: z.string().nullable(),
      cancel_at_period_end: z.boolean(),
      provider: z.string(),
      version: z.number(),
    })
    .nullable(),
  plan: billPlanSchema.optional(),
  pending_change: billPlanSchema
    .extend({ effective: z.string().nullable(), effective_at: z.string().nullable() })
    .nullable()
    .optional(),
  entitlements: z
    .array(
      z.object({
        key: z.string(),
        label: z.string(),
        type: z.string(),
        source: z.string(),
        enabled: z.boolean().nullable().optional(),
        limit: z.number().nullable().optional(),
        used: z.number().nullable().optional(),
      }),
    )
    .optional(),
  usage: z.array(billUsageSchema).optional(),
  usage_as_of: z.string().optional(),
  projected_overage_minor: z.number().optional(),
  next_invoice_estimate_minor: z.number().optional(),
  addons: z
    .array(
      z.object({
        code: z.string(),
        name: z.string(),
        quantity: z.number(),
        price_minor: z.number(),
        grants: z.record(z.string(), z.number()),
      }),
    )
    .optional(),
  open_invoices: z.array(billInvoiceSchema).optional(),
  recovery: z.string().nullable().optional(),
  profile: billProfileSchema.optional(),
  providers: billProvidersSchema,
  policy: z
    .object({
      tax_percent: z.number(),
      tax_label: z.string(),
      invoice_due_days: z.number(),
      grace_days: z.number(),
      cancellation: z.string(),
    })
    .optional(),
});
export type BillOverview = z.infer<typeof billOverviewSchema>;
export const billPlansSchema = z.object({
  plans: z.array(billPlanSchema),
  addons: z.array(
    z.object({
      code: z.string(),
      name: z.string(),
      price_minor: z.number(),
      currency: z.string(),
      grants: z.record(z.string(), z.number()),
    }),
  ),
  entitlement_labels: z.record(z.string(), z.string()),
  meter_labels: z.record(z.string(), z.string()),
});
export type BillPlans = z.infer<typeof billPlansSchema>;
export const billPreviewSchema = z.object({
  kind: z.string(),
  current: billPlanSchema,
  proposed: billPlanSchema,
  charge_now_minor: z.number(),
  charge_now_label: z.string(),
  effective_at: z.string(),
  note: z.string(),
  conflicts: z.array(
    z.object({
      entitlement: z.string(),
      label: z.string(),
      used: z.number().optional(),
      limit: z.number().optional(),
      effect: z.string(),
    }),
  ),
  overage_terms: z.record(z.string(), z.record(z.string(), z.unknown())),
  subscription_version: z.number(),
});
export type BillPreview = z.infer<typeof billPreviewSchema>;
export const billUsageDetailSchema = z.object({
  meter: z.string(),
  label: z.string(),
  unit: z.string(),
  definition: z.string(),
  period_start: z.string(),
  trend: z.array(z.object({ day: z.string(), quantity: z.number() })),
  events: z.array(
    z
      .object({
        source_module: z.string(),
        source_record_id: z.string().nullable(),
        quantity: z.number(),
        unit: z.string(),
        occurred_at: z.string(),
      })
      .passthrough(),
  ),
});
export type BillUsageDetail = z.infer<typeof billUsageDetailSchema>;
export const billAdminOverviewSchema = z.object({
  subscriptions: z.array(
    z.object({
      tenant_id: z.string(),
      tenant_name: z.string(),
      tenant_slug: z.string(),
      plan_code: z.string().nullable(),
      plan_version: z.number().nullable(),
      status: z.string().nullable(),
      current_period_end: z.string().nullable(),
      trial_end: z.string().nullable(),
      open_invoices: z.number(),
      open_minor: z.number(),
      currency: z.string().nullable(),
    }),
  ),
  catalog: z.array(z.record(z.string(), z.unknown())),
  providers: billProvidersSchema,
  provider_events: z.array(
    z.object({
      id: z.string(),
      provider: z.string(),
      event_id: z.string(),
      event_type: z.string(),
      status: z.string(),
      attempts: z.number(),
      error: z.string().nullable(),
      received_at: z.string(),
    }),
  ),
});
export type BillAdminOverview = z.infer<typeof billAdminOverviewSchema>;
export const billAdminTenantSchema = z.object({
  tenant_id: z.string(),
  status: z.string(),
  plan: billPlanSchema,
  period_start: z.string(),
  period_end: z.string(),
  trial_end: z.string().nullable(),
  grace_until: z.string().nullable(),
  usage: z.array(billUsageSchema),
  invoices: z.array(billInvoiceSchema),
  history: z.array(
    z.object({
      from: z.string().nullable(),
      to: z.string(),
      source: z.string(),
      details: z.record(z.string(), z.unknown()),
      at: z.string(),
    }),
  ),
  adjustments: z.array(
    z.object({
      id: z.string(),
      kind: z.string(),
      amount_minor: z.number(),
      status: z.string(),
      reason: z.string(),
      created_by: z.string().nullable(),
      created_at: z.string(),
    }),
  ),
  overrides: z.array(
    z.object({
      id: z.string(),
      key: z.string(),
      value: z.record(z.string(), z.unknown()),
      reason: z.string(),
      expires_at: z.string().nullable(),
      created_at: z.string(),
    }),
  ),
  profile: billProfileSchema,
});
export type BillAdminTenant = z.infer<typeof billAdminTenantSchema>;

// ---------------------------------------------------------------- Phase 20 security & ops (ADR-2001)
export const mfaStatusSchema = z.object({
  enabled: z.boolean(),
  enabled_at: z.string().nullable(),
  pending_enrollment: z.boolean(),
  recovery_codes_left: z.number(),
  session_verified: z.boolean(),
  available: z.boolean(),
  required_for_platform: z.boolean(),
});
export type MfaStatus = z.infer<typeof mfaStatusSchema>;
export const opsCheckSchema = z.object({
  key: z.string(),
  label: z.string(),
  status: z.enum(["passed", "failed", "needs_review", "not_tested", "risk_accepted"]),
  detail: z.string(),
  owner: z.string(),
  checked_at: z.string(),
});
export type OpsCheck = z.infer<typeof opsCheckSchema>;
export const opsHealthSchema = z.object({
  overall: z.string(),
  checks: z.array(opsCheckSchema),
  metrics: z.record(z.string(), z.number()),
  mfa: z.object({ platform_users: z.number(), with_mfa: z.number() }),
  checked_at: z.string(),
});
export type OpsHealth = z.infer<typeof opsHealthSchema>;
export const opsFindingSchema = z.object({
  id: z.string(),
  key: z.string().nullable(),
  title: z.string(),
  area: z.string(),
  severity: z.string(),
  status: z.string(),
  description: z.string(),
  mitigation: z.string().nullable(),
  evidence: z.string().nullable(),
  owner: z.string().nullable(),
  due_date: z.string().nullable(),
  acceptance_reason: z.string().nullable(),
  acceptance_expires_at: z.string().nullable(),
  updated_at: z.string().nullable(),
});
export type OpsFinding = z.infer<typeof opsFindingSchema>;
export const opsIncidentSchema = z.object({
  id: z.string(),
  title: z.string(),
  severity: z.string(),
  status: z.string(),
  category: z.string(),
  commander: z.string().nullable(),
  detected_at: z.string().nullable(),
  resolved_at: z.string().nullable(),
  summary: z.string(),
  timeline: z.array(z.object({ at: z.string(), note: z.string(), by: z.string() })),
  postmortem: z.string().nullable(),
});
export type OpsIncident = z.infer<typeof opsIncidentSchema>;
export const opsBackupsSchema = z.object({
  runs: z.array(
    z.object({
      id: z.string(),
      kind: z.string(),
      status: z.string(),
      started_at: z.string().nullable(),
      finished_at: z.string().nullable(),
      size_bytes: z.number().nullable(),
      sha256: z.string().nullable(),
      location: z.string().nullable(),
      encrypted: z.boolean(),
      error: z.string().nullable(),
    }),
  ),
  restore_tests: z.array(
    z.object({
      id: z.string(),
      backup_run_id: z.string().nullable(),
      status: z.string(),
      finished_at: z.string().nullable(),
      duration_s: z.number(),
      data_loss_window_s: z.number().nullable(),
      target: z.string(),
      checks: z.record(z.string(), z.unknown()),
      notes: z.string().nullable(),
    }),
  ),
  objectives: z.object({
    rpo: z.string().nullable(),
    rto: z.string().nullable(),
    note: z.string(),
  }),
});
export type OpsBackups = z.infer<typeof opsBackupsSchema>;
export const opsReleaseSchema = z.object({
  id: z.string(),
  version: z.string(),
  commit_sha: z.string(),
  environment: z.string(),
  artifacts: z.record(z.string(), z.unknown()),
  migration_head: z.string().nullable(),
  status: z.string(),
  deployed_at: z.string().nullable(),
  notes: z.string().nullable(),
  approvals: z.array(
    z.object({
      role: z.string(),
      decision: z.string(),
      approver_user_id: z.string().nullable(),
      note: z.string(),
      at: z.string().nullable(),
    }),
  ),
  missing_approvals: z.array(z.string()),
  go: z.boolean(),
});
export type OpsRelease = z.infer<typeof opsReleaseSchema>;
export const opsChecklistSchema = z.object({
  key: z.string(),
  section: z.string(),
  label: z.string(),
  status: z.string(),
  evidence: z.string().nullable(),
  updated_at: z.string().nullable(),
});
export type OpsChecklistItem = z.infer<typeof opsChecklistSchema>;
export const opsAuditSchema = z.object({
  id: z.string(),
  event_type: z.string(),
  outcome: z.string(),
  user: z.string().nullable(),
  actor_user_id: z.string().nullable(),
  ip: z.string().nullable(),
  request_id: z.string().nullable(),
  details: z.record(z.string(), z.unknown()),
  at: z.string(),
});
export type OpsAuditEvent = z.infer<typeof opsAuditSchema>;
export const privacySettingsSchema = z.object({
  transcript_retention_days: z.number().nullable(),
  intelligence_retention_days: z.number().nullable(),
  call_metadata_retention_days: z.number().nullable(),
  legal_hold: z.boolean(),
  legal_hold_reason: z.string().nullable(),
  legal_hold_set_at: z.string().nullable(),
});
export type PrivacySettings = z.infer<typeof privacySettingsSchema>;
export const privacyOverviewSchema = z.object({
  settings: privacySettingsSchema,
  recording_retention_days: z.number().nullable(),
  classification: z.array(z.object({ class: z.string(), examples: z.string(), rules: z.string() })),
  deletion_jobs: z.array(
    z.object({
      id: z.string(),
      trigger: z.string(),
      status: z.string(),
      counts: z.record(z.string(), z.number()),
      error: z.string().nullable(),
      created_at: z.string(),
    }),
  ),
});
export type PrivacyOverview = z.infer<typeof privacyOverviewSchema>;
export const dataRequestSchema = z.object({
  id: z.string(),
  kind: z.string(),
  lead_id: z.string(),
  subject: z.string(),
  verification: z.string(),
  reason: z.string().nullable(),
  status: z.string(),
  requested_by: z.string().nullable(),
  decided_by: z.string().nullable(),
  decided_at: z.string().nullable(),
  result: z.record(z.string(), z.unknown()),
  export_available: z.boolean(),
  export_expires_at: z.string().nullable(),
  created_at: z.string(),
});
export type DataRequest = z.infer<typeof dataRequestSchema>;

// ---- Customizable shell: per-user UI preferences (/me/ui-preferences) ----
const prefKeys = z.array(z.string()).max(40);
const orderedPrefsSchema = z.object({ order: prefKeys, hidden: prefKeys });
export const panelSizeSchema = z.enum(["third", "half", "wide", "full"]);
export type PanelSize = z.infer<typeof panelSizeSchema>;
const pagePrefsSchema = z.object({ order: prefKeys, hidden: prefKeys, collapsed: prefKeys });
export type PagePrefs = z.infer<typeof pagePrefsSchema>;
export const uiPreferencesSchema = z.object({
  version: z.literal(1),
  sidebar: orderedPrefsSchema.extend({ pinned: prefKeys, width: z.number().int().nullable() }),
  topnav: orderedPrefsSchema,
  // Defaults keep layouts saved before widget sizes and page panels existed valid.
  dashboard: orderedPrefsSchema.extend({
    sizes: z.record(z.string(), panelSizeSchema).default({}),
  }),
  pages: z.record(z.string(), pagePrefsSchema).default({}),
});
export type UiPreferences = z.infer<typeof uiPreferencesSchema>;
export const uiPreferencesResponseSchema = z.object({
  preferences: uiPreferencesSchema,
  updated_at: z.string().nullable(),
});
