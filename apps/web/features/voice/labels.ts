import type { BadgeTone } from "@/components/ui";

export const STATE_LABEL: Record<string, { label: string; tone: BadgeTone }> = {
  created: { label: "Waiting for call", tone: "neutral" },
  initializing: { label: "Connecting", tone: "info" },
  ready: { label: "Ready", tone: "info" },
  listening: { label: "Listening", tone: "success" },
  transcribing: { label: "Caller speaking", tone: "success" },
  processing: { label: "Thinking", tone: "info" },
  speaking: { label: "AI speaking", tone: "success" },
  interrupted: { label: "Interrupted", tone: "warning" },
  recovering: { label: "Recovering", tone: "warning" },
  ending: { label: "Ending", tone: "neutral" },
  completed: { label: "Completed", tone: "neutral" },
  failed: { label: "Failed", tone: "danger" },
};

export function stateLabel(state: string): { label: string; tone: BadgeTone } {
  return STATE_LABEL[state] ?? { label: state, tone: "neutral" };
}

export const REASON_LABEL: Record<string, string> = {
  stream_stopped: "Call ended",
  transport_disconnected: "Line disconnected",
  closed_by_engine: "Ended by the AI",
  opt_out: "Caller opted out",
  silence: "Caller silent",
  max_duration: "Time limit reached",
  failures: "Repeated provider errors",
  stt_failure: "Speech recognition lost",
  stt_unavailable: "Speech recognition unavailable",
  engine_unavailable: "Engine not configured",
  start_timeout: "Audio never started",
  binding_mismatch: "Stream refused (wrong call)",
  protocol_error: "Invalid audio stream",
  idle_timeout: "Audio stopped",
};

export const LATENCY_LABEL: Record<string, string> = {
  response_ms: "Response (turn end → first AI audio)",
  llm_first_token_ms: "Model first token",
  tts_first_audio_ms: "Voice first audio",
  stt_partial_ms: "First transcript",
  endpointing_ms: "End-of-turn wait",
  llm_complete_ms: "Model reply complete",
  egress_ms: "Audio send",
  interrupt_detect_ms: "Barge-in detection",
  cancel_ms: "Barge-in cancel",
};

export const COMPONENT_LABEL: Record<string, string> = {
  stt: "Speech recognition",
  llm: "Language model",
  tts: "Voice",
};

export function ms(v: number | null | undefined): string {
  return v == null ? "—" : `${Math.round(v)} ms`;
}
