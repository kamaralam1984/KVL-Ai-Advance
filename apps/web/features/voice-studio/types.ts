/** Mirrors apps/api/app/services/voice_studio/schema.py (the server validates everything). */
export interface VoiceProfileConfig {
  schema_version: 1;
  provider: "elevenlabs" | "kvl_local";
  model: string;
  voice_id: string;
  voice_name: string;
  language: "multi" | "hi" | "en";
  settings: { speed: number; stability: number; similarity_boost: number; style: number };
  gain_db: number;
  output: {
    format: "ulaw_8000" | "pcm_16000" | "mp3_44100_128";
    transport: "twilio_media_streams";
    streaming: boolean;
  };
  preview_text: string;
}

export const DEFAULT_PROFILE: VoiceProfileConfig = {
  schema_version: 1,
  provider: "elevenlabs",
  model: "eleven_flash_v2_5",
  voice_id: "",
  voice_name: "",
  language: "multi",
  settings: { speed: 1, stability: 0.5, similarity_boost: 0.75, style: 0 },
  gain_db: 0,
  output: { format: "ulaw_8000", transport: "twilio_media_streams", streaming: true },
  preview_text: "",
};

export const LANGUAGE_LABEL: Record<string, string> = {
  multi: "Hinglish (auto)",
  hi: "Hindi",
  en: "English",
};

/** Short display names for ISO language codes in the provider catalog. */
export const ISO_LANGUAGE: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  ta: "Tamil",
  ja: "Japanese",
  zh: "Chinese",
  de: "German",
  fr: "French",
  ko: "Korean",
  pt: "Portuguese",
  it: "Italian",
  es: "Spanish",
  id: "Indonesian",
  nl: "Dutch",
  tr: "Turkish",
  fil: "Filipino",
  pl: "Polish",
  sv: "Swedish",
  bg: "Bulgarian",
  ro: "Romanian",
  ar: "Arabic",
  cs: "Czech",
  el: "Greek",
  fi: "Finnish",
  hr: "Croatian",
  ms: "Malay",
  sk: "Slovak",
  da: "Danish",
  uk: "Ukrainian",
  ru: "Russian",
  hu: "Hungarian",
  no: "Norwegian",
  vi: "Vietnamese",
};

export function asProfileConfig(raw: Record<string, unknown>): VoiceProfileConfig {
  const r = raw as Partial<VoiceProfileConfig>;
  return {
    ...DEFAULT_PROFILE,
    ...r,
    settings: { ...DEFAULT_PROFILE.settings, ...(r.settings ?? {}) },
    output: { ...DEFAULT_PROFILE.output, ...(r.output ?? {}) },
  };
}

export const DEFAULT_PREVIEW_TEXT =
  "Namaste! Main aapki AI assistant hoon. Kya abhi baat karne ka sahi samay hai?";
