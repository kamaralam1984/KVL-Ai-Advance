# ruff: noqa: E501
"""Allowlisted triggers and actions (spec §5, §9). Only what is listed here can be used.

Each action declares the permission its workflow's publisher must still hold when it
runs, whether it is sensitive (publishing needs an explicit confirmation), and which
context field it needs (e.g. a lead id). Actions that would need an interface that does
not exist yet (single AI call request, SMS/WhatsApp to contacts) are not offered.
"""

from __future__ import annotations

from typing import Any, Final

LEAD_FIELDS: Final = ["lead_id", "status", "source", "priority", "assigned_user_id", "consent_status", "eligibility", "do_not_contact",
                      "tags", "has_phone", "has_email", "changed"]  # fmt: skip
CALL_FIELDS: Final = [
    "call_id",
    "lead_id",
    "direction",
    "channel",
    "status",
    "duration_seconds",
    "agent_user_id",
]

TRIGGERS: Final[dict[str, dict[str, Any]]] = {
    "lead.created": {"module": "crm", "label": "Lead created", "fields": LEAD_FIELDS},
    "lead.updated": {"module": "crm", "label": "Lead updated", "fields": LEAD_FIELDS},
    "lead.status_changed": {"module": "crm", "label": "Lead status changed", "fields": [*LEAD_FIELDS, "from_status", "to_status"]},
    "lead.assigned": {"module": "crm", "label": "Lead assigned", "fields": LEAD_FIELDS},
    "lead.tag_added": {"module": "crm", "label": "Tag added to a lead", "fields": [*LEAD_FIELDS, "added_tags"]},
    "lead.tag_removed": {"module": "crm", "label": "Tag removed from a lead", "fields": LEAD_FIELDS},
    "lead.do_not_contact_set": {"module": "crm", "label": "Lead marked do-not-contact", "fields": LEAD_FIELDS},
    "call.ended": {"module": "telephony", "label": "Call ended", "fields": CALL_FIELDS},
    "call.disposition_saved": {"module": "dialer", "label": "Call outcome saved", "fields": [*CALL_FIELDS, "outcome"]},
    "call.followup_created": {"module": "dialer", "label": "Call follow-up created", "fields": [*CALL_FIELDS, "follow_up_at"]},
    "callcenter.queue_entry_created": {"module": "callcenter", "label": "Caller entered a queue", "fields": ["call_id", "queue_id", "lead_id"]},
    "callcenter.agent_status_changed": {"module": "callcenter", "label": "Agent status changed", "fields": ["user_id", "status"]},
    "campaign.started": {"module": "campaigns", "label": "Campaign started", "fields": ["campaign_id", "from_status", "to_status"]},
    "campaign.paused": {"module": "campaigns", "label": "Campaign paused", "fields": ["campaign_id", "from_status", "to_status"]},
    "campaign.completed": {"module": "campaigns", "label": "Campaign completed", "fields": ["campaign_id", "from_status", "to_status"]},
    "call_intelligence.completed": {"module": "intelligence", "label": "Call analysis finished", "fields": ["call_id", "lead_id", "status", "labels", "signal"]},
    "call_intelligence.review_completed": {"module": "intelligence", "label": "Quality review submitted",
                                           "fields": ["call_id", "review_id", "overall_score", "passed", "agent_user_id"]},
    "workflow.approval_decided": {"module": "workflows", "label": "Workflow approval decided", "fields": ["approval_id", "execution_id", "status"]},
}  # fmt: skip

# key → label, category, required context field, permission the publisher must hold, sensitive, config fields
ACTIONS: Final[dict[str, dict[str, Any]]] = {
    "crm.add_tag": {"label": "Add a tag", "category": "CRM", "needs": "lead_id", "permission": "crm.leads.edit_all", "sensitive": False,
                    "config": {"tag": "text"}},
    "crm.remove_tag": {"label": "Remove a tag", "category": "CRM", "needs": "lead_id", "permission": "crm.leads.edit_all", "sensitive": False,
                       "config": {"tag": "text"}},
    "crm.set_status": {"label": "Set lead status", "category": "CRM", "needs": "lead_id", "permission": "crm.leads.edit_all", "sensitive": False,
                       "config": {"status": "lead_status"}},
    "crm.assign": {"label": "Assign lead", "category": "CRM", "needs": "lead_id", "permission": "crm.leads.assign", "sensitive": False,
                   "config": {"user_id": "member"}},
    "crm.add_note": {"label": "Add a note", "category": "CRM", "needs": "lead_id", "permission": "crm.notes.write", "sensitive": False,
                     "config": {"text": "template"}},
    "crm.set_next_action": {"label": "Set next action (reminder)", "category": "Tasks", "needs": "lead_id", "permission": "crm.leads.edit_all",
                            "sensitive": False, "config": {"in_hours": "hours", "note": "optional_template"}},
    "callcenter.create_follow_up": {"label": "Create call follow-up", "category": "Call Center", "needs": "call_id",
                                    "permission": "dialer.create_follow_up", "sensitive": False,
                                    "config": {"in_hours": "hours", "note": "optional_template", "assignee": "assignee"}},
    "intelligence.request_analysis": {"label": "Re-run call analysis", "category": "Call Intelligence", "needs": "call_id",
                                      "permission": "intelligence.process", "sensitive": False, "config": {}},
    "notify.in_app": {"label": "In-app notification", "category": "Notifications", "needs": None, "permission": None, "sensitive": False,
                      "config": {"recipient": "recipient", "title": "template", "body": "optional_template"}},
    "notify.email": {"label": "Email a team member", "category": "Notifications", "needs": None, "permission": None, "sensitive": False,
                     "config": {"recipient": "recipient", "title": "template", "body": "optional_template"}},
    "http.post": {"label": "Send to a registered endpoint", "category": "Integrations", "needs": None, "permission": "workflow.manage_webhooks",
                  "sensitive": True, "config": {"endpoint_id": "endpoint", "fields": "field_list"}},
    "campaign.pause": {"label": "Pause a campaign", "category": "Campaigns", "needs": None, "permission": "campaigns.operate", "sensitive": True,
                       "config": {"campaign_id": "campaign"}},
}  # fmt: skip

NODE_TYPES: Final = ("condition", "branch", "action", "delay", "approval", "wait_event", "end")
OPERATORS: Final = ("equals", "not_equals", "contains", "not_contains", "starts_with", "ends_with", "empty", "not_empty", "gt", "gte", "lt",
                    "lte", "before", "after", "is_true", "is_false", "in", "count_gt", "count_lt")  # fmt: skip
MAX_NODES: Final = 50
MAX_WAIT_MINUTES: Final = 60 * 24 * 30  # 30 days
