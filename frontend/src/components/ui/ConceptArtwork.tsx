"use client";

import type { ConceptType } from "@/types/workspace";

type AccentTone = "vermilion" | "cobalt" | "forest" | "muted";

const ACCENT_COLORS: Record<AccentTone, { stroke: string; fill: string; soft: string }> = {
  vermilion: { stroke: "#E04F33", fill: "#E04F33", soft: "#FDF1EE" },
  cobalt: { stroke: "#1D4ED8", fill: "#1D4ED8", soft: "#EEF3FE" },
  forest: { stroke: "#15803D", fill: "#15803D", soft: "#ECFDF3" },
  muted: { stroke: "#8A8D96", fill: "#8A8D96", soft: "#F1EFEA" },
};

interface ConceptArtworkProps {
  conceptType: ConceptType;
  accent?: AccentTone;
  className?: string;
}

export function ConceptArtwork({
  conceptType,
  accent = "vermilion",
  className = "h-[72px] w-[120px]",
}: ConceptArtworkProps) {
  const palette = ACCENT_COLORS[accent];

  if (conceptType === "foundational_logic") {
    return (
      <svg
        viewBox="0 0 120 72"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className={className}
        aria-hidden="true"
      >
        <rect
          x="10"
          y="14"
          width="38"
          height="20"
          rx="4"
          fill="#FFFFFF"
          stroke="#141518"
          strokeWidth="1.5"
        />
        <text
          x="29"
          y="27"
          textAnchor="middle"
          fill="#141518"
          fontSize="9"
          fontFamily="monospace"
          fontWeight="600"
        >
          x = 5
        </text>
        <path
          d="M48 24H62L72 15L82 24L72 33L62 24"
          fill={palette.soft}
          stroke={palette.stroke}
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
        <path
          d="M72 33V50H88"
          stroke="#141518"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M82 24H100"
          stroke={palette.stroke}
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <circle cx="104" cy="24" r="4.5" fill={palette.fill} />
        <rect
          x="88"
          y="42"
          width="22"
          height="16"
          rx="3.5"
          fill="#FFFFFF"
          stroke="#141518"
          strokeWidth="1.5"
        />
        <line
          x1="93"
          y1="50"
          x2="105"
          y2="50"
          stroke="#52555E"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
      </svg>
    );
  }

  if (conceptType === "memory_and_pointers") {
    return (
      <svg
        viewBox="0 0 120 72"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className={className}
        aria-hidden="true"
      >
        {/* Contiguous byte-address cells */}
        <rect
          x="12"
          y="34"
          width="30"
          height="22"
          rx="3"
          fill="#FFFFFF"
          stroke="#141518"
          strokeWidth="1.5"
        />
        <rect
          x="45"
          y="34"
          width="30"
          height="22"
          rx="3"
          fill={palette.soft}
          stroke={palette.stroke}
          strokeWidth="1.5"
        />
        <rect
          x="78"
          y="34"
          width="30"
          height="22"
          rx="3"
          fill="#FFFFFF"
          stroke="#141518"
          strokeWidth="1.5"
        />
        <text x="27" y="48" textAnchor="middle" fill="#52555E" fontSize="8" fontFamily="monospace">
          0x00
        </text>
        <text x="60" y="48" textAnchor="middle" fill={palette.stroke} fontSize="8" fontFamily="monospace" fontWeight="700">
          0x04
        </text>
        <text x="93" y="48" textAnchor="middle" fill="#52555E" fontSize="8" fontFamily="monospace">
          0x08
        </text>
        {/* Curved pointer arc */}
        <path
          d="M27 32C27 14 60 12 60 28"
          stroke={palette.stroke}
          strokeWidth="1.75"
          strokeLinecap="round"
        />
        <path
          d="M56.5 24.5L60 29L63.5 24.5"
          stroke={palette.stroke}
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="27" cy="34" r="2.5" fill={palette.fill} />
      </svg>
    );
  }

  if (conceptType === "recursive_abstraction") {
    return (
      <svg
        viewBox="0 0 120 72"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className={className}
        aria-hidden="true"
      >
        {/* Stepped isometric call-stack frames */}
        <rect
          x="16"
          y="12"
          width="64"
          height="14"
          rx="3"
          fill="#FFFFFF"
          stroke="#141518"
          strokeWidth="1.5"
        />
        <rect
          x="26"
          y="29"
          width="64"
          height="14"
          rx="3"
          fill="#FFFFFF"
          stroke="#141518"
          strokeWidth="1.5"
        />
        <rect
          x="36"
          y="46"
          width="64"
          height="14"
          rx="3"
          fill={palette.soft}
          stroke={palette.stroke}
          strokeWidth="1.75"
        />
        <text x="48" y="22" textAnchor="middle" fill="#52555E" fontSize="7.5" fontFamily="monospace">
          f(3)
        </text>
        <text x="58" y="39" textAnchor="middle" fill="#52555E" fontSize="7.5" fontFamily="monospace">
          f(2)
        </text>
        <text x="68" y="56" textAnchor="middle" fill={palette.stroke} fontSize="7.5" fontFamily="monospace" fontWeight="700">
          base(1)
        </text>
        <path
          d="M96 19C106 19 106 49 102 52"
          stroke={palette.stroke}
          strokeWidth="1.5"
          strokeDasharray="3 2"
          strokeLinecap="round"
        />
      </svg>
    );
  }

  // pointer_data_structures
  return (
    <svg
      viewBox="0 0 120 72"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {/* Node 1 */}
      <rect
        x="8"
        y="24"
        width="34"
        height="22"
        rx="4"
        fill="#FFFFFF"
        stroke="#141518"
        strokeWidth="1.5"
      />
      <line x1="28" y1="24" x2="28" y2="46" stroke="#141518" strokeWidth="1.2" />
      <circle cx="35" cy="35" r="2.2" fill={palette.fill} />
      {/* Arrow 1 */}
      <path d="M42 35H54" stroke={palette.stroke} strokeWidth="1.6" strokeLinecap="round" />
      <path d="M51 32L55 35L51 38" stroke={palette.stroke} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      {/* Node 2 */}
      <rect
        x="56"
        y="24"
        width="34"
        height="22"
        rx="4"
        fill={palette.soft}
        stroke={palette.stroke}
        strokeWidth="1.5"
      />
      <line x1="76" y1="24" x2="76" y2="46" stroke={palette.stroke} strokeWidth="1.2" />
      <circle cx="83" cy="35" r="2.2" fill={palette.fill} />
      {/* Arrow to NULL */}
      <path d="M90 35H100" stroke="#141518" strokeWidth="1.5" strokeLinecap="round" />
      <text x="109" y="38" textAnchor="middle" fill="#8A8D96" fontSize="7.5" fontFamily="monospace" fontWeight="700">
        NULL
      </text>
    </svg>
  );
}
