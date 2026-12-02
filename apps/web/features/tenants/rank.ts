/** Mirrors the API's rank rules for UI hints only (the API enforces them). */
export const ROLE_RANK: Record<string, number> = {
  owner: 50,
  admin: 40,
  manager: 30,
  agent: 20,
  viewer: 10,
};

export const ROLE_OPTIONS = [
  { value: "admin", label: "Admin" },
  { value: "manager", label: "Manager" },
  { value: "agent", label: "Agent" },
  { value: "viewer", label: "Viewer" },
] as const;

/** Roles the actor may assign to others (owners may also make owners). */
export function assignableRoles(actorRole: string, includeOwner = false) {
  const base =
    actorRole === "owner"
      ? ROLE_OPTIONS
      : ROLE_OPTIONS.filter((o) => ROLE_RANK[o.value]! < (ROLE_RANK[actorRole] ?? 0));
  return includeOwner && actorRole === "owner"
    ? [{ value: "owner", label: "Owner" }, ...base]
    : [...base];
}

export function canManageMember(actorRole: string, targetRole: string, isSelf: boolean): boolean {
  if (isSelf) return false;
  if (actorRole === "owner") return true;
  return (ROLE_RANK[targetRole] ?? 99) < (ROLE_RANK[actorRole] ?? 0);
}
