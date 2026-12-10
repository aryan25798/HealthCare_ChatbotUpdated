interface AegisLogoProps {
  size?: number
  className?: string
}

export function AegisLogo({ size = 28, className = '' }: AegisLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <rect
        x="1"
        y="1"
        width="30"
        height="30"
        rx="8"
        className="fill-aegis-teal dark:fill-teal-500/20 stroke-aegis-teal dark:stroke-teal-400/50"
        strokeWidth="1.25"
      />
      <path
        d="M16 7.5L23 10.6V15.9C23 20.4 19.95 23.95 16 25.1C12.05 23.95 9 20.4 9 15.9V10.6L16 7.5Z"
        className="stroke-white dark:stroke-teal-300"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path
        d="M16 12.2V19.2M12.5 15.7H19.5"
        className="stroke-white dark:stroke-teal-300"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  )
}
