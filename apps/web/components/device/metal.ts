import type { CSSProperties } from "react";

/** Polished-gold surfaces shared by the knob and every switch (one material). */
export const GOLD_PLATE =
  "linear-gradient(145deg, #fff4c2 0%, #f3c64d 18%, #c48a1c 42%, #f7d978 58%, #a86f12 80%, #e8b84a 100%)";
export const GOLD_BRUSHED =
  "repeating-linear-gradient(90deg, rgba(255,255,255,.08) 0 1px, rgba(0,0,0,.06) 1px 3px), " +
  GOLD_PLATE;
export const GOLD_RING =
  "conic-gradient(from 210deg, #8a5a0c, #fff4c2, #e2ac2f, #5c3a05, #f3c64d, #8a5a0c)";
export const SCREW: CSSProperties = {
  width: 9,
  height: 9,
  borderRadius: 999,
  background: "radial-gradient(circle at 35% 30%, #fff4c2, #b07b18 60%, #5c3a05)",
  boxShadow: "inset 0 0 0 1px rgba(0,0,0,.35)",
};
export const ENGRAVE: CSSProperties = {
  color: "#2a1a02",
  textShadow: "0 1px 0 rgba(255,244,194,.7)",
  fontWeight: 800,
  letterSpacing: ".08em",
};
