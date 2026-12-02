import type { ReactNode } from "react";

import { Breadcrumb, type Crumb } from "./breadcrumb";

export function PageHeader({
  title,
  description,
  breadcrumbs,
  actions,
}: {
  title: string;
  description?: ReactNode;
  breadcrumbs?: Crumb[];
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {breadcrumbs ? <Breadcrumb items={breadcrumbs} /> : null}
        <h1 className="mt-1 text-xl font-semibold tracking-[-0.015em] text-shell-text sm:text-[22px]">
          {title}
        </h1>
        {description ? (
          <p className="mt-1 max-w-3xl text-sm text-shell-muted">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
