import type { Situation } from "../data/situations";

const common = { width: 28, height: 28, viewBox: "0 0 28 28", fill: "none", stroke: "currentColor", strokeWidth: 2, "aria-hidden": true } as const;

export function SituationIcon({ situation }: { situation: Situation }) {
  switch (situation) {
    case "fired":
      return (
        <svg {...common} strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 4H6v20h6" />
          <path d="M15 14h10M21 10l4 4-4 4" />
        </svg>
      );
    case "resigned":
      return (
        <svg {...common} strokeLinejoin="round">
          <rect x="4" y="7" width="20" height="15" rx="2" />
          <path d="M4 9l10 7 10-7" />
        </svg>
      );
    case "leave":
      return (
        <svg {...common} strokeLinecap="round">
          <rect x="4" y="6" width="20" height="18" rx="2" />
          <path d="M4 11h20M9 3v5M19 3v5" />
          <circle cx="14" cy="17" r="2.5" />
        </svg>
      );
    case "overtime":
      return (
        <svg {...common} strokeLinecap="round">
          <circle cx="14" cy="15" r="10" />
          <path d="M14 9v6l4 3M11 3h6" />
        </svg>
      );
  }
}

export function Logo() {
  return (
    <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true">
      <rect width="34" height="34" rx="9" fill="#fff" />
      <path
        d="M17 7v20M9 12h16M11 12l-4 8a4 4 0 0 0 8 0zM23 12l-4 8a4 4 0 0 0 8 0z"
        fill="none"
        stroke="#1f3fd1"
        strokeWidth="2"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function InfoIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" className="info-icon">
      <circle cx="9" cy="9" r="8" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M9 5v5M9 12.5v.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

export function Chevron() {
  return (
    <svg className="chev" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="2" />
    </svg>
  );
}
