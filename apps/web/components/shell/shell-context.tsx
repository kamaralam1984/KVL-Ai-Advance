"use client";

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

interface ShellContextValue {
  collapsed: boolean;
  toggleCollapsed: () => void;
}

const ShellContext = createContext<ShellContextValue>({
  collapsed: false,
  toggleCollapsed: () => {},
});
const KEY = "kvl.sidebar.collapsed";

/** Sidebar collapse state, remembered per browser (a convenience, not app state). */
export function ShellProvider({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    let stored = false;
    try {
      stored = window.localStorage.getItem(KEY) === "1";
    } catch {
      /* storage unavailable */
    }
    if (stored) {
      const id = setTimeout(() => setCollapsed(true), 0);
      return () => clearTimeout(id);
    }
  }, []);
  const toggleCollapsed = useCallback(() => {
    setCollapsed((c) => {
      try {
        window.localStorage.setItem(KEY, c ? "0" : "1");
      } catch {
        /* ignore */
      }
      return !c;
    });
  }, []);
  const value = useMemo(() => ({ collapsed, toggleCollapsed }), [collapsed, toggleCollapsed]);
  return <ShellContext.Provider value={value}>{children}</ShellContext.Provider>;
}

export function useShell(): ShellContextValue {
  return useContext(ShellContext);
}
