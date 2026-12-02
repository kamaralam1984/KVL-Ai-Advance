"use client";

import { KeyRound } from "lucide-react";

import { Badge, ErrorState, Panel, Skeleton } from "@/components/ui";
import { api } from "@/lib/api/client";

import { useTenantData } from "./use-tenant-data";

const loadRoles = (id: string) => api.tenantRoles(id).then((r) => r.roles);

export function RolesTab() {
  const { data, error, reload } = useTenantData(loadRoles);
  if (error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load roles" description={error} onRetry={reload} />
      </Panel>
    );
  if (!data)
    return (
      <Panel>
        <Skeleton className="h-40" />
      </Panel>
    );
  return (
    <Panel title="Workspace roles" icon={<KeyRound size={16} />}>
      <p className="mb-3 text-sm text-panel-muted">
        System roles apply to every workspace. Custom roles are not available yet. Permissions for
        calling, CRM and campaigns are added as those modules ship.
      </p>
      <ul className="flex flex-col divide-y divide-panel-border">
        {data.map((r) => (
          <li key={r.key} className="py-3">
            <p className="font-medium">{r.name}</p>
            <p className="text-[13px] text-panel-muted">{r.description}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {r.permissions.map((p) => (
                <Badge key={p} className="font-mono normal-case">
                  {p}
                </Badge>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
