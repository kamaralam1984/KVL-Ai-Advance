"use client";

import { useRouter } from "next/navigation";

import { useToast } from "@/components/ui";

import { LeadForm } from "./lead-form";

export function NewLead() {
  const router = useRouter();
  const { notify } = useToast();
  return (
    <LeadForm
      onCancel={() => router.push("/crm/leads")}
      onSaved={(lead) => {
        notify({ tone: "success", title: "Lead created", description: lead.name });
        router.push(`/crm/leads/${lead.id}`);
      }}
    />
  );
}
