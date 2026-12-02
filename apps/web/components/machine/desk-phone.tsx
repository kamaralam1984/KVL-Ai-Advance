/** Decorative desk-telephone illustration (inline SVG, no raster asset). */
export function DeskPhone({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 240 180" className={className} aria-hidden="true" focusable="false">
      <defs>
        {/* Polished gold body and handset, silver keys (owner request). */}
        <linearGradient id="dp-body" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff1b0" />
          <stop offset="0.25" stopColor="#f3c64d" />
          <stop offset="0.6" stopColor="#c48d12" />
          <stop offset="1" stopColor="#8a5f0c" />
        </linearGradient>
        <linearGradient id="dp-handset" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff6c8" />
          <stop offset="0.3" stopColor="#ffd83a" />
          <stop offset="0.7" stopColor="#d39a1f" />
          <stop offset="1" stopColor="#9a6a10" />
        </linearGradient>
        <linearGradient id="dp-face" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#e2ac2f" />
          <stop offset="0.5" stopColor="#ffd83a" />
          <stop offset="1" stopColor="#b8840f" />
        </linearGradient>
        <linearGradient id="dp-key" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.45" stopColor="#d9dde3" />
          <stop offset="1" stopColor="#8b9099" />
        </linearGradient>
        <radialGradient id="dp-shadow" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#000" stopOpacity="0.55" />
          <stop offset="1" stopColor="#000" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="124" cy="170" rx="104" ry="10" fill="url(#dp-shadow)" />
      {/* base */}
      <path
        d="M40 160 L60 84 Q64 72 78 72 H190 Q204 72 208 84 L226 160 Q228 170 216 170 H52 Q38 170 40 160 Z"
        fill="url(#dp-body)"
        stroke="#7a5208"
        strokeWidth="1"
      />
      <path
        d="M66 86 Q68 80 76 80 H192 Q200 80 202 86 L214 150 H54 Z"
        fill="url(#dp-face)"
        opacity="0.9"
      />
      {/* keypad */}
      {Array.from({ length: 12 }).map((_, i) => {
        const col = i % 3;
        const row = Math.floor(i / 3);
        return (
          <rect
            key={i}
            x={146 + col * 18}
            y={98 + row * 12}
            width="14"
            height="8"
            rx="2"
            fill="url(#dp-key)"
            stroke="#5b6068"
            strokeWidth="0.6"
          />
        );
      })}
      {/* small display */}
      <rect
        x="82"
        y="98"
        width="52"
        height="20"
        rx="3"
        fill="#0a1a1f"
        stroke="#7a5208"
        strokeWidth="1"
      />
      <rect x="86" y="106" width="30" height="2" rx="1" fill="#2e5560" />
      {/* cradle */}
      <path
        d="M58 76 Q60 62 76 62 H192 Q208 62 210 76"
        fill="none"
        stroke="#6b4708"
        strokeWidth="6"
        strokeLinecap="round"
      />
      {/* handset */}
      <path
        d="M44 70 Q38 44 64 36 L84 31 Q98 28 100 42 L101 50 Q102 58 92 60 Q134 52 176 60 Q166 58 167 50 L168 42 Q170 28 184 31 L204 36 Q230 44 224 70 Q222 80 208 80 H60 Q46 80 44 70 Z"
        fill="url(#dp-handset)"
        stroke="#8a5f0c"
        strokeWidth="1"
      />
      <path
        d="M70 40 Q86 34 94 40"
        fill="none"
        stroke="#ffffff"
        strokeOpacity="0.7"
        strokeWidth="1.2"
        strokeLinecap="round"
      />
      <path
        d="M174 40 Q182 34 198 40"
        fill="none"
        stroke="#ffffff"
        strokeOpacity="0.7"
        strokeWidth="1.2"
        strokeLinecap="round"
      />
    </svg>
  );
}
