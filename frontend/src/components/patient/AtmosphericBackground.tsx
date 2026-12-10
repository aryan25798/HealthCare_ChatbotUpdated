import { useTheme } from '../ui'

/**
 * Full-viewport art-directed Aegis healthcare atmosphere using optimized responsive WebP plates
 * for Light/Dark and Desktop/Mobile viewports, with subtle contrast veils across chat states.
 */
export function AtmosphericBackground({
  hasActiveChat = false,
}: {
  hasActiveChat?: boolean
}) {
  const { theme } = useTheme()
  const isDark = theme === 'dark'

  return (
    <div
      aria-hidden="true"
      className="fixed inset-0 z-0 pointer-events-none overflow-hidden select-none bg-[#EEF3F1] dark:bg-[#0D1A18]"
    >
      {/* Light Mode Art Plate (responsive mobile 9:16 / desktop 16:9) */}
      <picture
        className={`absolute inset-0 block w-full h-full transition-opacity duration-500 motion-reduce:transition-none ${
          isDark ? 'opacity-0' : 'opacity-100'
        }`}
      >
        <source media="(max-width: 767px)" srcSet="/aegis-bg-light-mobile.webp" type="image/webp" />
        <img
          src="/aegis-bg-light.webp"
          alt=""
          decoding="async"
          fetchPriority="high"
          className="w-full h-full object-cover object-[28%_bottom] md:object-center"
        />
      </picture>

      {/* Dark Mode Twilight Art Plate (responsive mobile 9:16 / desktop 16:9) */}
      <picture
        className={`absolute inset-0 block w-full h-full transition-opacity duration-500 motion-reduce:transition-none ${
          isDark ? 'opacity-100' : 'opacity-0'
        }`}
      >
        <source media="(max-width: 767px)" srcSet="/aegis-bg-dark-mobile.webp" type="image/webp" />
        <img
          src="/aegis-bg-dark.webp"
          alt=""
          decoding="async"
          className="w-full h-full object-cover object-[28%_bottom] md:object-center"
        />
      </picture>

      {/* Gentle adaptive veil: keeps artwork luminous on welcome, deepens legibility during chat */}
      <div
        className={`absolute inset-0 transition-colors duration-500 motion-reduce:transition-none ${
          hasActiveChat
            ? 'bg-white/25 dark:bg-[#0A1514]/30'
            : 'bg-white/5 dark:bg-[#0A1514]/15'
        }`}
      />
    </div>
  )
}
