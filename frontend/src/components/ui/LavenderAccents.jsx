/**
 * Reusable botanical lavender, glass bubble, molecular SVG accents,
 * feature outline icons, and How It Works step illustrations.
 */

export function MolecularWatermark({ className = '' }) {
  return (
    <svg
      className={className}
      viewBox="0 0 260 220"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <polygon
        points="82,34 128,60 128,112 82,138 36,112 36,60"
        stroke="currentColor"
        strokeWidth="1.6"
        opacity="0.48"
      />
      <polygon
        points="174,86 220,112 220,164 174,190 128,164 128,112"
        stroke="currentColor"
        strokeWidth="1.6"
        opacity="0.34"
      />
      <line x1="82" y1="34" x2="82" y2="10" stroke="currentColor" strokeWidth="1.4" opacity="0.45" />
      <line x1="128" y1="60" x2="168" y2="38" stroke="currentColor" strokeWidth="1.4" opacity="0.45" />
      <line x1="220" y1="112" x2="248" y2="96" stroke="currentColor" strokeWidth="1.4" opacity="0.35" />
      <circle cx="82" cy="34" r="4.5" fill="currentColor" opacity="0.55" />
      <circle cx="128" cy="60" r="4" fill="currentColor" opacity="0.45" />
      <circle cx="128" cy="112" r="5" fill="currentColor" opacity="0.6" />
      <circle cx="174" cy="86" r="4" fill="currentColor" opacity="0.45" />
      <circle cx="174" cy="190" r="4.5" fill="currentColor" opacity="0.4" />
      <circle cx="168" cy="38" r="3.5" fill="currentColor" opacity="0.4" />
    </svg>
  )
}

export function BotanicalLavenderSprig({ className = '' }) {
  return (
    <svg
      className={className}
      viewBox="0 0 140 220"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        d="M70 206C68 158 72 104 76 34"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        opacity="0.55"
      />
      <ellipse cx="64" cy="48" rx="8" ry="13" transform="rotate(-24 64 48)" fill="currentColor" opacity="0.32" />
      <ellipse cx="86" cy="54" rx="8" ry="13" transform="rotate(24 86 54)" fill="currentColor" opacity="0.32" />
      <ellipse cx="60" cy="76" rx="9" ry="14" transform="rotate(-28 60 76)" fill="currentColor" opacity="0.28" />
      <ellipse cx="86" cy="82" rx="9" ry="14" transform="rotate(28 86 82)" fill="currentColor" opacity="0.28" />
      <ellipse cx="58" cy="106" rx="9" ry="14" transform="rotate(-30 58 106)" fill="currentColor" opacity="0.24" />
      <ellipse cx="84" cy="112" rx="9" ry="14" transform="rotate(30 84 112)" fill="currentColor" opacity="0.24" />
      <path
        d="M68 154C50 146 38 134 32 122C46 124 59 135 68 154Z"
        stroke="currentColor"
        strokeWidth="1.5"
        opacity="0.45"
      />
      <path
        d="M70 166C88 158 100 146 106 134C92 136 79 147 70 166Z"
        stroke="currentColor"
        strokeWidth="1.5"
        opacity="0.45"
      />
    </svg>
  )
}

export function FlaskIcon() {
  return (
    <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M12 5h8M14 5v6.2l-5.6 10.1A2.8 2.8 0 0 0 10.8 25.5h10.4a2.8 2.8 0 0 0 2.4-4.2L18 11.2V5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M9.8 19.2h12.4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" opacity="0.65" />
      <circle cx="14.2" cy="22.1" r="1.1" fill="currentColor" />
      <circle cx="17.8" cy="21.4" r="0.9" fill="currentColor" />
    </svg>
  )
}

export function SkinProfileIcon() {
  return (
    <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <circle cx="16" cy="16" r="10.5" stroke="currentColor" strokeWidth="1.5" opacity="0.45" />
      <path d="M15.8 9.2c3 0 5 2.2 5 5.2 0 3.2-1.8 5.8-4.8 5.8s-4.6-2.4-4.6-5.6c0-3 1.6-5.4 4.4-5.4Z" stroke="currentColor" strokeWidth="1.7" />
      <path d="M10.4 24.4c1.3-2 3.3-3 5.6-3s4.3 1 5.6 3" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

export function ShieldCheckIcon() {
  return (
    <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M16 4.8 7.5 8.2v6.6c0 5.4 3.6 10.2 8.5 11.9 4.9-1.7 8.5-6.5 8.5-11.9V8.2L16 4.8Z" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" />
      <path d="m12.3 15.8 2.5 2.5 5-5.2" stroke="currentColor" strokeWidth="1.85" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function DiamondEssenceIcon() {
  return (
    <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M9.5 7.5h13l4.2 5.7L16 25.8 5.3 13.2 9.5 7.5Z" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" />
      <path d="M5.5 13.2h21M12.2 7.5l-1.8 5.7L16 25.5l5.6-12.3-1.8-5.7" stroke="currentColor" strokeWidth="1.45" strokeLinejoin="round" opacity="0.7" />
    </svg>
  )
}

export function SearchBarIllustration() {
  return (
    <svg viewBox="0 0 110 56" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <rect x="6" y="14" width="84" height="26" rx="13" fill="#FFFFFF" stroke="#C9B2EA" strokeWidth="1.8" />
      <line x1="18" y1="27" x2="54" y2="27" stroke="#C9B2EA" strokeWidth="3" strokeLinecap="round" />
      <circle cx="80" cy="27" r="9.5" fill="#E9DDF8" stroke="#9672C7" strokeWidth="2" />
      <line x1="87" y1="34" x2="96" y2="43" stroke="#9672C7" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  )
}

export function MoleculeStepIllustration() {
  return (
    <svg viewBox="0 0 110 56" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <line x1="26" y1="34" x2="46" y2="22" stroke="#9672C7" strokeWidth="2" />
      <line x1="46" y1="22" x2="66" y2="34" stroke="#9672C7" strokeWidth="2" />
      <line x1="66" y1="34" x2="84" y2="18" stroke="#C9B2EA" strokeWidth="2" />
      <line x1="46" y1="22" x2="46" y2="10" stroke="#C9B2EA" strokeWidth="2" />
      <circle cx="26" cy="34" r="6.5" fill="#E9DDF8" stroke="#9672C7" strokeWidth="1.8" />
      <circle cx="46" cy="22" r="7.5" fill="#FFFFFF" stroke="#9672C7" strokeWidth="2" />
      <circle cx="66" cy="34" r="6" fill="#E9DDF8" stroke="#9672C7" strokeWidth="1.8" />
      <circle cx="84" cy="18" r="5" fill="#C9B2EA" />
      <circle cx="46" cy="10" r="4" fill="#C9B2EA" />
    </svg>
  )
}

export function ChecklistIllustration() {
  return (
    <svg viewBox="0 0 110 56" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <rect x="28" y="6" width="46" height="44" rx="8" fill="#FFFFFF" stroke="#C9B2EA" strokeWidth="1.8" />
      <rect x="42" y="3" width="18" height="7" rx="3.5" fill="#9672C7" />
      <path d="m36 20 2.5 2.5 4.2-4.4" stroke="#9672C7" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <line x1="47" y1="20" x2="66" y2="20" stroke="#C9B2EA" strokeWidth="2.4" strokeLinecap="round" />
      <path d="m36 30 2.5 2.5 4.2-4.4" stroke="#9672C7" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <line x1="47" y1="30" x2="64" y2="30" stroke="#C9B2EA" strokeWidth="2.4" strokeLinecap="round" />
      <path d="m36 40 2.5 2.5 4.2-4.4" stroke="#9672C7" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <line x1="47" y1="40" x2="61" y2="40" stroke="#C9B2EA" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  )
}

export function DropperIcon() {
  return <FlaskIcon />
}

export function BotanicalBarrierIcon() {
  return <SkinProfileIcon />
}

export function ExplainableNodeIcon() {
  return <ShieldCheckIcon />
}
