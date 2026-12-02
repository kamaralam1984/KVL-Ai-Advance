import type { ReactNode } from "react";

import { Panel, TableShell, type Column } from "@/components/ui";

/** TableShell with row objects (`cells[key]`), inside a titled panel. */
export function CcTable({
  caption,
  columns,
  rows,
  empty,
}: {
  caption: string;
  columns: Column[];
  rows: { id: string; cells: Record<string, ReactNode> }[];
  empty: string;
}) {
  return (
    <Panel title={caption}>
      <TableShell
        caption={caption}
        columns={columns}
        isEmpty={rows.length === 0}
        empty={<p className="px-2 py-3 text-sm text-panel-muted">{empty}</p>}
      >
        {rows.map((r) => (
          <tr key={r.id} className="border-b border-panel-border last:border-0">
            {columns.map((c) => (
              <td
                key={c.key}
                className={`px-2 py-2 align-top break-words ${c.align === "right" ? "text-right" : ""}`}
              >
                {r.cells[c.key]}
              </td>
            ))}
          </tr>
        ))}
      </TableShell>
    </Panel>
  );
}
