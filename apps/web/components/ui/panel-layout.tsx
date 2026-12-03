"use client";

import {
  ArrowDown,
  ArrowUp,
  ChevronsDownUp,
  ChevronsUpDown,
  EyeOff,
  MoreHorizontal,
} from "lucide-react";
import {
  createContext,
  type KeyboardEvent,
  type ReactNode,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import { cn } from "@/lib/utilities/cn";
import { panelKeyFromTitle } from "@/lib/ui-preferences";

/**
 * Page panel layout contract. The shell provides it (features/preferences/page-layout);
 * `Panel` consumes it. Without a provider — tests, isolated renders, or regions that opt
 * out with <PanelLayoutScope off> — panels render exactly as before.
 */
export interface PanelState {
  hidden: boolean;
  collapsed: boolean;
  /** CSS `order` inside the panel's section, or undefined for the natural order. */
  order: number | undefined;
  canMoveEarlier: boolean;
  canMoveLater: boolean;
}

export interface PanelLayoutApi {
  register: (instance: string, baseKey: string) => () => void;
  /** Gives the provider the panel's element (null while hidden) so it can find its section. */
  attach: (instance: string, el: HTMLElement | null) => void;
  /** Updates the label shown in Customize layout (live counts in titles). */
  rename: (instance: string, label: string) => void;
  /** Final key for an instance (duplicates on a page get "-2", "-3"…). */
  keyFor: (instance: string, baseKey: string) => string;
  state: (key: string) => PanelState;
  setHidden: (key: string, hidden: boolean) => void;
  setCollapsed: (key: string, collapsed: boolean) => void;
  move: (key: string, direction: -1 | 1) => void;
}

const PanelLayoutContext = createContext<PanelLayoutApi | null>(null);

export const PanelLayoutProviderContext = PanelLayoutContext.Provider;

/** Turns page-panel controls off for a region (e.g. widgets with their own layout). */
export function PanelLayoutScope({ off, children }: { off: boolean; children: ReactNode }) {
  const parent = useContext(PanelLayoutContext);
  return (
    <PanelLayoutContext.Provider value={off ? null : parent}>
      {children}
    </PanelLayoutContext.Provider>
  );
}

const NO_LAYOUT: PanelState = {
  hidden: false,
  collapsed: false,
  order: undefined,
  canMoveEarlier: false,
  canMoveLater: false,
};

function titleText(title: ReactNode): string | null {
  if (typeof title === "string") return title;
  if (typeof title === "number") return null;
  if (Array.isArray(title)) {
    const parts = title.filter((t) => typeof t === "string" || typeof t === "number");
    return parts.length === title.length ? parts.join("") : null;
  }
  return null;
}

export interface PanelLayoutBinding {
  managed: boolean;
  key: string | null;
  label: string;
  state: PanelState;
  api: PanelLayoutApi | null;
}

/**
 * Hooks a Panel into the page layout. A panel is customizable when it has a text title
 * (or an explicit `panelId`); untitled panels stay fixed so nothing disappears without a
 * visible way to bring it back.
 */
export function usePanelLayout(
  title: ReactNode,
  panelId?: string,
): [PanelLayoutBinding, (el: HTMLElement | null) => void] {
  const api = useContext(PanelLayoutContext);
  const instance = useId();
  const [el, setEl] = useState<HTMLElement | null>(null);
  const text = titleText(title);
  const baseKey = panelId ?? (text ? panelKeyFromTitle(text) : null);
  const label = text?.trim() || panelId || "";
  const managed = Boolean(api && baseKey);
  const key = managed ? api!.keyFor(instance, baseKey!) : null;

  // These api functions are stable; depending on the whole api would re-register on every
  // layout change. Label changes (live counts) only rename the panel, never re-key it.
  const register = api?.register;
  const attach = api?.attach;
  const rename = api?.rename;
  useLayoutEffect(() => {
    if (!register || !baseKey) return;
    return register(instance, baseKey);
  }, [register, baseKey, instance]);
  useLayoutEffect(() => {
    if (rename && baseKey) rename(instance, label);
  }, [rename, baseKey, instance, label]);
  useLayoutEffect(() => {
    if (attach && baseKey) attach(instance, el);
  }, [attach, baseKey, instance, el]);

  // The element setter is returned separately: it is a callback ref for the panel root.
  return [
    {
      managed,
      key,
      label,
      state: managed && key ? api!.state(key) : NO_LAYOUT,
      api: managed ? api : null,
    },
    setEl,
  ];
}

/** The "⋯" menu in a panel header: collapse, move earlier/later, hide. */
export function PanelMenu({ binding }: { binding: PanelLayoutBinding }) {
  const { api, key, label, state } = binding;
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return;
    items.current.find(Boolean)?.focus();
    const onDown = (e: PointerEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);

  if (!api || !key) return null;

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) requestAnimationFrame(() => trigger.current?.focus());
  };
  const onMenuKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const list = items.current.filter((b): b is HTMLButtonElement => Boolean(b && !b.disabled));
    const at = list.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      list[(at + step + list.length) % list.length]?.focus();
    } else if (e.key === "Home" || e.key === "End") {
      e.preventDefault();
      (e.key === "Home" ? list[0] : list[list.length - 1])?.focus();
    } else if (e.key === "Tab") setOpen(false);
  };
  const entries: {
    label: string;
    icon: ReactNode;
    disabled?: boolean;
    run: () => void;
  }[] = [
    state.collapsed
      ? {
          label: "Expand panel",
          icon: <ChevronsUpDown size={15} />,
          run: () => api.setCollapsed(key, false),
        }
      : {
          label: "Collapse to title bar",
          icon: <ChevronsDownUp size={15} />,
          run: () => api.setCollapsed(key, true),
        },
    {
      label: "Move earlier",
      icon: <ArrowUp size={15} />,
      disabled: !state.canMoveEarlier,
      run: () => api.move(key, -1),
    },
    {
      label: "Move later",
      icon: <ArrowDown size={15} />,
      disabled: !state.canMoveLater,
      run: () => api.move(key, 1),
    },
    { label: "Hide panel", icon: <EyeOff size={15} />, run: () => api.setHidden(key, true) },
  ];

  return (
    <div ref={wrap} className="relative">
      <button
        ref={trigger}
        type="button"
        aria-label={`Panel options: ${label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "kvl-panel-menu-trigger inline-flex size-8 items-center justify-center rounded-[var(--radius-sm)]",
          "text-current opacity-70 hover:opacity-100 focus-visible:opacity-100",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-gold",
          // 44px touch target without enlarging the header
          "relative after:absolute after:-inset-1.5 after:content-['']",
        )}
      >
        <MoreHorizontal size={17} aria-hidden="true" />
      </button>
      {open ? (
        <div
          id={menuId}
          role="menu"
          aria-label={`${label} options`}
          onKeyDown={onMenuKey}
          className="absolute top-full right-0 z-[var(--z-dropdown)] mt-1.5 flex min-w-[13rem] flex-col rounded-[var(--radius-md)] border border-shell-border bg-shell-surface p-1 text-shell-text shadow-[var(--shadow-overlay)]"
        >
          {entries.map((it, i) => (
            <button
              key={it.label}
              ref={(el) => {
                items.current[i] = el;
              }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              disabled={it.disabled}
              onClick={() => {
                it.run();
                close(it.label !== "Hide panel");
              }}
              className="flex min-h-11 items-center gap-2.5 rounded-[var(--radius-sm)] px-3 text-left text-[13px] hover:bg-shell-elevated focus-visible:bg-shell-elevated focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-40"
            >
              <span aria-hidden="true" className="text-shell-muted">
                {it.icon}
              </span>
              {it.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
