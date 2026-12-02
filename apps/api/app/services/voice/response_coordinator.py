"""Response coordinator / speech chunker (Phase 8.5, spec §10, §11), ADR-801.

Turns streamed LLM text into speakable chunks for TTS:
- emit at a sentence end once a chunk has `min_chars`; at a clause break
  (comma/semicolon) once it has `max_chars`; never split a word;
- strip markup that cannot be spoken;
- stop at the policy's reply limit (the caller should not hear an endless reply);
- track generated, emitted and cancelled text so barge-in can record what was said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

_SENTENCE_END: Final = re.compile(r"[.!?।]+[\"')\]]*\s")
_CLAUSE_END: Final = re.compile(r"[,;:]\s")
_MARKUP: Final = re.compile(r"[*_#`>|~]+|^\s*[-•]\s+", re.MULTILINE)
_LINK: Final = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def speakable(text: str) -> str:
    text = _LINK.sub(r"\1", text)
    text = _MARKUP.sub(" ", text)
    return re.sub(r"[ \t]+", " ", text.replace("\n", " "))


@dataclass
class SpeechChunker:
    max_total_chars: int
    min_chars: int = 24
    max_chars: int = 160
    _buffer: str = ""
    generated: str = ""
    emitted: list[str] = field(default_factory=list)
    truncated: bool = False
    cancelled: bool = False

    def feed(self, delta: str) -> list[str]:
        """Add streamed text; returns chunks ready to speak (in order)."""
        if self.cancelled or self.truncated:
            return []
        self.generated += delta
        self._buffer += speakable(delta)
        out: list[str] = []
        while True:
            chunk = self._next_chunk()
            if chunk is None:
                break
            out.extend(self._admit(chunk))
            if self.truncated:
                break
        return out

    def finish(self) -> list[str]:
        if self.cancelled or self.truncated:
            return []
        rest = self._buffer.strip()
        self._buffer = ""
        return self._admit(rest) if rest else []

    def cancel(self) -> str:
        """Barge-in: drop everything not yet emitted; returns the dropped text."""
        self.cancelled = True
        dropped, self._buffer = self._buffer, ""
        return dropped

    @property
    def emitted_text(self) -> str:
        return " ".join(self.emitted)

    def _next_chunk(self) -> str | None:
        buf = self._buffer
        for m in _SENTENCE_END.finditer(buf):
            if m.end() >= self.min_chars:
                return self._take(m.end())
        if len(buf) >= self.max_chars:
            clause = [m.end() for m in _CLAUSE_END.finditer(buf, 0, self.max_chars)]
            if clause:
                return self._take(clause[-1])
            space = buf.rfind(" ", 0, self.max_chars)
            if space > 0:
                return self._take(space + 1)
        return None

    def _take(self, end: int) -> str:
        chunk, self._buffer = self._buffer[:end], self._buffer[end:]
        return chunk.strip()

    def _admit(self, chunk: str) -> list[str]:
        if not chunk:
            return []
        used = len(self.emitted_text)
        room = self.max_total_chars - used - (1 if self.emitted else 0)
        if len(chunk) > room:
            self.truncated = True
            # Something complete was already said: stop cleanly rather than speak a
            # dangling fragment. Only a first chunk is shortened (at a word boundary).
            if room <= 0 or self.emitted:
                return []
            cut = chunk.rfind(" ", 0, room)
            chunk = chunk[:cut].rstrip(" ,;:") if cut > 0 else ""
            if not chunk:
                return []
        self.emitted.append(chunk)
        return [chunk]
