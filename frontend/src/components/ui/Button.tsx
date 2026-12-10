import { forwardRef, type ButtonHTMLAttributes } from 'react'
import { Loader2 } from 'lucide-react'

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'subtle'
type ButtonSize = 'xs' | 'sm' | 'md'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    'bg-forest hover:bg-forest-hover dark:bg-[#235E4C] dark:hover:bg-[#1B4D3E] text-white border border-transparent',
  secondary:
    'bg-white hover:bg-stoneWarm dark:bg-pine-elevated dark:hover:bg-[#2A322E] text-charcoal dark:text-[#F3F2EE] border border-stoneBorder dark:border-pine-border',
  subtle:
    'bg-forest-soft hover:bg-[#E1EDE8] dark:bg-[#1C332B] dark:hover:bg-[#233F36] text-forest dark:text-[#A3D5C3] border border-[#CFE0D8] dark:border-[#2C4D41]',
  ghost:
    'bg-transparent hover:bg-stoneWarm dark:hover:bg-pine-elevated text-charcoal-muted dark:text-[#A8AEA9] border border-transparent',
  danger:
    'bg-red-700 hover:bg-red-800 text-white border border-transparent',
}

const SIZE_CLASSES: Record<ButtonSize, string> = {
  xs: 'h-7 px-2.5 text-[11px] rounded-md gap-1',
  sm: 'h-8 px-3 text-xs rounded-lg gap-1.5',
  md: 'h-9 px-4 text-xs sm:text-sm rounded-lg gap-2',
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = 'secondary',
      size = 'sm',
      loading = false,
      disabled,
      className = '',
      children,
      type = 'button',
      ...props
    },
    ref
  ) => {
    return (
      <button
        ref={ref}
        type={type}
        disabled={disabled || loading}
        className={`inline-flex items-center justify-center whitespace-nowrap font-medium transition-colors duration-150 active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-forest/50 dark:focus-visible:ring-forest-bright/50 focus-visible:ring-offset-1 dark:focus-visible:ring-offset-pine-canvas disabled:opacity-50 disabled:pointer-events-none select-none ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
        {...props}
      >
        {loading && <Loader2 className="w-3.5 h-3.5 animate-spin flex-shrink-0" />}
        {children}
      </button>
    )
  }
)

Button.displayName = 'Button'
