interface AegisWordmarkProps {
  hospitalName?: string
  showTagline?: boolean
  compact?: boolean
  className?: string
}

/**
 * Refined botanical lotus-leaf emblem (zero shield, zero medical cross, zero robot).
 */
export function AegisLotusMark({
  size = 26,
  className = '',
}: {
  size?: number
  className?: string
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`flex-shrink-0 ${className}`}
      aria-hidden="true"
    >
      <circle
        cx="16"
        cy="16"
        r="14.5"
        className="fill-forest dark:fill-[#1D5B53]"
      />
      {/* Central botanical leaf */}
      <path
        d="M16 7.5C13.5 11.2 13.5 16.5 16 21.5C18.5 16.5 18.5 11.2 16 7.5Z"
        className="fill-white/95"
      />
      {/* Left petal */}
      <path
        d="M14.8 21.5C10.5 19.6 8.6 15.6 9.5 11.6C12.5 13.4 14.3 16.8 14.8 21.5Z"
        className="fill-white/80"
      />
      {/* Right petal */}
      <path
        d="M17.2 21.5C21.5 19.6 23.4 15.6 22.5 11.6C19.5 13.4 17.7 16.8 17.2 21.5Z"
        className="fill-white/80"
      />
      {/* Delicate base arc */}
      <path
        d="M11.5 23.2C14.3 24.4 17.7 24.4 20.5 23.2"
        stroke="white"
        strokeOpacity="0.85"
        strokeWidth="1.4"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function AegisWordmark({
  hospitalName = 'Aegis Multi-Specialty Hospital',
  showTagline = false,
  compact = false,
  className = '',
}: AegisWordmarkProps) {
  const isDefaultName = hospitalName.toLowerCase().startsWith('aegis')
  const brand = isDefaultName ? 'Aegis' : hospitalName
  const subtitle = isDefaultName ? 'Multi-Specialty Hospital' : ''

  return (
    <div className={`inline-flex items-center gap-2.5 min-w-0 ${className}`}>
      <AegisLotusMark size={26} />
      <div className="inline-flex items-baseline gap-2.5 min-w-0">
        <span className="font-serif text-[21px] sm:text-[22px] font-medium tracking-[-0.02em] text-forest dark:text-[#EDF3F1] leading-none">
          {brand}
        </span>
        {subtitle && !compact && (
          <>
            <span
              aria-hidden="true"
              className="hidden sm:inline-block h-3.5 w-px bg-stoneBorder dark:bg-pine-border self-center"
            />
            <span className="hidden sm:inline text-[12px] font-medium text-charcoal-muted dark:text-[#A7BAB5] truncate">
              {subtitle}
            </span>
          </>
        )}
        {showTagline && !compact && (
          <>
            <span
              aria-hidden="true"
              className="hidden lg:inline-block h-3.5 w-px bg-stoneBorder dark:bg-pine-border self-center"
            />
            <span className="hidden lg:inline text-[11px] font-normal text-charcoal-subtle dark:text-[#768C87] truncate">
              Care Today. Healthier Tomorrow.
            </span>
          </>
        )}
      </div>
    </div>
  )
}

/**
 * Preserved export name for AdminPortal compatibility.
 */
export function AegisLogo({
  size = 28,
  className = '',
}: {
  size?: number
  className?: string
}) {
  return <AegisLotusMark size={size} className={className} />
}
