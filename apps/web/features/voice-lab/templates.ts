import type { EqKey } from "@/lib/audio/voice-chain";
import type { ScaleKey } from "@/lib/audio/autotune";

/** Every value here drives a real audio node in the Voice Lab chain. */
export interface VoiceSettings {
  pitch: number; // semitones, -12..12
  eq: Record<EqKey, number>; // dB, -12..12
  warmth: number; // 0..100 %
  compression: number; // 0..100 %
  room: number; // 0..100 % wet
  autotune: { on: boolean; key: number; scale: ScaleKey; speed: number };
}

export interface VoiceTemplate {
  id: string;
  name: string;
  description: string;
  builtIn: boolean;
  settings: VoiceSettings;
}

const FLAT: VoiceSettings["eq"] = { low: 0, lowmid: 0, mid: 0, presence: 0, air: 0 };
const AT_OFF: VoiceSettings["autotune"] = { on: false, key: 0, scale: "chromatic", speed: 40 };

export const DEFAULT_SETTINGS: VoiceSettings = {
  pitch: 0,
  eq: FLAT,
  warmth: 0,
  compression: 0,
  room: 0,
  autotune: AT_OFF,
};

const t = (
  id: string,
  name: string,
  description: string,
  s: Partial<VoiceSettings>,
): VoiceTemplate => ({
  id,
  name,
  description,
  builtIn: true,
  settings: {
    ...DEFAULT_SETTINGS,
    ...s,
    eq: { ...FLAT, ...(s.eq ?? {}) },
    autotune: { ...AT_OFF, ...(s.autotune ?? {}) },
  },
});

/** Original sound designs (no imitation of any real person's voice). */
export const BUILT_IN_TEMPLATES: VoiceTemplate[] = [
  t("natural", "Natural", "Everything flat: your voice as captured.", {}),
  t(
    "phone-clear",
    "Phone clear",
    "Cuts boom and hiss, lifts presence: easy to understand on a call.",
    {
      eq: { low: -8, lowmid: -2, mid: 1, presence: 5, air: -6 },
      compression: 45,
    },
  ),
  t("warm-radio", "Warm radio", "Full low end, gentle saturation and steady level.", {
    eq: { low: 4, lowmid: 1, mid: -1, presence: 2, air: -2 },
    warmth: 35,
    compression: 55,
  }),
  t("podcast", "Studio podcast", "Controlled dynamics, clear top end, a touch of room.", {
    eq: { low: 2, lowmid: -3, mid: 0, presence: 3, air: 3 },
    compression: 65,
    room: 8,
  }),
  t("deep", "Deep & calm", "Lower pitch with more body.", {
    pitch: -3,
    eq: { low: 3, lowmid: 1, mid: 0, presence: -1, air: -2 },
    compression: 30,
  }),
  t("bright", "Bright & energetic", "Slightly higher pitch with sparkle.", {
    pitch: 2,
    eq: { low: -2, lowmid: -1, mid: 1, presence: 4, air: 4 },
    compression: 35,
  }),
  t("pop-tune", "Pop auto-tune", "Smooth pitch correction to C major.", {
    eq: { low: 0, lowmid: -2, mid: 0, presence: 3, air: 3 },
    compression: 50,
    room: 15,
    autotune: { on: true, key: 0, scale: "major", speed: 35 },
  }),
  t(
    "hard-tune",
    "Hard tune (robotic)",
    "Instant chromatic correction: the classic robotic effect.",
    {
      warmth: 25,
      compression: 50,
      autotune: { on: true, key: 0, scale: "chromatic", speed: 0 },
    },
  ),
  t("hall", "Large hall", "Spacious reverb on a clean voice.", {
    eq: { low: -1, lowmid: -1, mid: 0, presence: 2, air: 2 },
    compression: 25,
    room: 45,
  }),
];

const STORE_KEY = "kvl.voiceLab.templates.v1";
const MAX_CUSTOM = 20;

/** Custom templates live in this browser only (localStorage); nothing is uploaded. */
export function loadCustom(): VoiceTemplate[] {
  try {
    const raw = window.localStorage.getItem(STORE_KEY);
    const list = raw ? (JSON.parse(raw) as VoiceTemplate[]) : [];
    return Array.isArray(list)
      ? list
          .filter((x) => x && typeof x.name === "string" && x.settings)
          .map((x) => ({
            ...x,
            builtIn: false,
            settings: {
              ...DEFAULT_SETTINGS,
              ...x.settings,
              eq: { ...FLAT, ...(x.settings.eq ?? {}) },
              autotune: { ...AT_OFF, ...(x.settings.autotune ?? {}) },
            },
          }))
      : [];
  } catch {
    return [];
  }
}

const listeners = new Set<() => void>();

/** useSyncExternalStore plumbing: the raw stored string is the snapshot. */
export function subscribeCustom(cb: () => void): () => void {
  listeners.add(cb);
  const onStorage = (e: StorageEvent) => e.key === STORE_KEY && cb();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
}
export function customSnapshot(): string {
  try {
    return window.localStorage.getItem(STORE_KEY) ?? "[]";
  } catch {
    return "[]";
  }
}

export function saveCustom(list: VoiceTemplate[]): boolean {
  try {
    window.localStorage.setItem(STORE_KEY, JSON.stringify(list.slice(0, MAX_CUSTOM)));
    listeners.forEach((cb) => cb());
    return true;
  } catch {
    return false;
  }
}

export { MAX_CUSTOM };
