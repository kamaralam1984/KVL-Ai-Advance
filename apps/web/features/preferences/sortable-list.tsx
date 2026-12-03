"use client";

import { ChevronsDownUp, ChevronsUpDown, Eye, EyeOff, GripVertical, Pin } from "lucide-react";
import {
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  useId,
  useRef,
  useState,
} from "react";

import { cn } from "@/lib/utilities/cn";

export interface SortableItem {
  key: string;
  label: string;
  icon?: ReactNode;
  hint?: string;
  hidden: boolean;
  pinned?: boolean;
  /** Page panels: shown as a title bar only. */
  collapsed?: boolean;
  /** Items that cannot be hidden (e.g. the page you are on) say why. */
  lockedReason?: string;
}

/**
 * Reorderable list for the Customize panel. Drag the grip with a mouse, pen or finger
 * (pointer events, so it works on touch screens), or focus the grip and use Arrow Up /
 * Arrow Down. Every move is announced to screen readers. Order changes apply live.
 */
export function SortableList({
  label,
  items,
  onMove,
  onToggleHidden,
  onTogglePinned,
  onToggleCollapsed,
  extra,
  reorderable = true,
}: {
  label: string;
  items: SortableItem[];
  onMove: (from: number, to: number) => void;
  onToggleHidden: (key: string, hidden: boolean) => void;
  onTogglePinned?: (key: string, pinned: boolean) => void;
  onToggleCollapsed?: (key: string, collapsed: boolean) => void;
  /** Extra per-item controls (e.g. a width picker), placed before the show/hide toggle. */
  extra?: (item: SortableItem) => ReactNode;
  /** False when the section's order is fixed by the page: no drag handles are shown. */
  reorderable?: boolean;
}) {
  const hintId = useId();
  const rows = useRef<Map<string, HTMLLIElement>>(new Map());
  const grips = useRef<Map<string, HTMLButtonElement>>(new Map());
  const [dragging, setDragging] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");

  function moveTo(key: string, to: number) {
    const from = items.findIndex((i) => i.key === key);
    if (from < 0 || to < 0 || to >= items.length || to === from) return;
    onMove(from, to);
    setAnnounce(`${items[from]!.label} moved to position ${to + 1} of ${items.length}.`);
  }

  function onGripKey(e: KeyboardEvent<HTMLButtonElement>, key: string, index: number) {
    let to: number | null = null;
    if (e.key === "ArrowUp") to = index - 1;
    else if (e.key === "ArrowDown") to = index + 1;
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = items.length - 1;
    if (to === null) return;
    e.preventDefault();
    moveTo(key, to);
    // Keep focus on the moved item's grip after React re-renders the list.
    requestAnimationFrame(() => grips.current.get(key)?.focus());
  }

  function onPointerDown(e: PointerEvent<HTMLButtonElement>, key: string) {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(key);
  }

  function onPointerMove(e: PointerEvent<HTMLButtonElement>, key: string) {
    if (dragging !== key) return;
    const y = e.clientY;
    const from = items.findIndex((i) => i.key === key);
    // Target = the row whose vertical middle the pointer has passed.
    let to = from;
    items.forEach((it, idx) => {
      const el = rows.current.get(it.key);
      if (!el || it.key === key) return;
      const r = el.getBoundingClientRect();
      const mid = r.top + r.height / 2;
      if (idx < from && y < mid) to = Math.min(to, idx);
      if (idx > from && y > mid) to = Math.max(to, idx);
    });
    if (to !== from) moveTo(key, to);
  }

  function endDrag(e: PointerEvent<HTMLButtonElement>) {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    setDragging(null);
  }

  return (
    <div>
      <p id={hintId} className="sr-only">
        Drag the handle, or focus it and press Arrow Up or Arrow Down to move the item.
      </p>
      <ul aria-label={label} className="flex flex-col gap-1.5">
        {items.map((it, index) => (
          <li
            key={it.key}
            ref={(el) => {
              if (el) rows.current.set(it.key, el);
              else rows.current.delete(it.key);
            }}
            className={cn(
              "flex min-h-11 items-center gap-2 rounded-[var(--radius-sm)] border bg-shell-elevated/60 pr-1.5 pl-1",
              "motion-safe:transition-[box-shadow,border-color] motion-safe:duration-[var(--duration-fast)]",
              dragging === it.key
                ? "kvl-sort-dragging border-accent-gold/70 shadow-[var(--shadow-overlay)]"
                : "border-shell-border",
              it.hidden && "opacity-60",
            )}
          >
            {reorderable ? (
              <button
                type="button"
                ref={(el) => {
                  if (el) grips.current.set(it.key, el);
                  else grips.current.delete(it.key);
                }}
                aria-label={`Move ${it.label}, position ${index + 1} of ${items.length}`}
                aria-describedby={hintId}
                onKeyDown={(e) => onGripKey(e, it.key, index)}
                onPointerDown={(e) => onPointerDown(e, it.key)}
                onPointerMove={(e) => onPointerMove(e, it.key)}
                onPointerUp={endDrag}
                onPointerCancel={endDrag}
                className={cn(
                  "inline-flex size-11 shrink-0 touch-none items-center justify-center rounded-[var(--radius-sm)] text-shell-muted",
                  "hover:bg-shell-elevated hover:text-shell-text",
                  dragging === it.key ? "cursor-grabbing" : "cursor-grab",
                )}
              >
                <GripVertical size={18} aria-hidden="true" />
              </button>
            ) : (
              <span aria-hidden="true" className="w-2 shrink-0" />
            )}
            {it.icon ? (
              <span aria-hidden="true" className="shrink-0 text-shell-muted">
                {it.icon}
              </span>
            ) : null}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13.5px] text-shell-text">{it.label}</span>
              {it.hint ? (
                <span className="block truncate text-[11.5px] text-shell-muted">{it.hint}</span>
              ) : null}
            </span>
            {onTogglePinned ? (
              <button
                type="button"
                aria-pressed={Boolean(it.pinned)}
                aria-label={it.pinned ? `Unpin ${it.label}` : `Pin ${it.label} to the top`}
                title={it.pinned ? "Unpin" : "Pin to top"}
                disabled={it.hidden}
                onClick={() => onTogglePinned(it.key, !it.pinned)}
                className={cn(
                  "inline-flex size-11 shrink-0 items-center justify-center rounded-[var(--radius-sm)]",
                  "hover:bg-shell-elevated disabled:cursor-not-allowed disabled:opacity-40",
                  it.pinned ? "text-accent-gold" : "text-shell-muted hover:text-shell-text",
                )}
              >
                <Pin
                  size={17}
                  aria-hidden="true"
                  fill={it.pinned ? "currentColor" : "none"}
                  strokeWidth={it.pinned ? 2 : 1.6}
                />
                {it.pinned ? <span className="sr-only">(pinned)</span> : null}
              </button>
            ) : null}
            {extra ? extra(it) : null}
            {onToggleCollapsed ? (
              <button
                type="button"
                aria-pressed={Boolean(it.collapsed)}
                aria-label={it.collapsed ? `Expand ${it.label}` : `Collapse ${it.label}`}
                title={it.collapsed ? "Expand" : "Collapse to title bar"}
                disabled={it.hidden}
                onClick={() => onToggleCollapsed(it.key, !it.collapsed)}
                className={cn(
                  "inline-flex size-11 shrink-0 items-center justify-center rounded-[var(--radius-sm)]",
                  "hover:bg-shell-elevated disabled:cursor-not-allowed disabled:opacity-40",
                  it.collapsed ? "text-accent-gold" : "text-shell-muted hover:text-shell-text",
                )}
              >
                {it.collapsed ? (
                  <ChevronsUpDown size={17} aria-hidden="true" />
                ) : (
                  <ChevronsDownUp size={17} aria-hidden="true" />
                )}
              </button>
            ) : null}
            <button
              type="button"
              aria-pressed={!it.hidden}
              aria-label={it.hidden ? `Show ${it.label}` : `Hide ${it.label}`}
              title={it.lockedReason ?? (it.hidden ? "Show" : "Hide")}
              disabled={Boolean(it.lockedReason)}
              onClick={() => onToggleHidden(it.key, !it.hidden)}
              className={cn(
                "inline-flex size-11 shrink-0 items-center justify-center rounded-[var(--radius-sm)]",
                "hover:bg-shell-elevated disabled:cursor-not-allowed disabled:opacity-40",
                it.hidden ? "text-shell-muted" : "text-shell-text",
              )}
            >
              {it.hidden ? (
                <EyeOff size={17} aria-hidden="true" />
              ) : (
                <Eye size={17} aria-hidden="true" />
              )}
            </button>
          </li>
        ))}
      </ul>
      <p aria-live="polite" className="sr-only">
        {announce}
      </p>
    </div>
  );
}
