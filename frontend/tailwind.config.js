/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        aegis: {
          canvas: '#FAF9F7',
          surface: '#FFFFFF',
          navy: '#0A0F1A',
          navySurface: '#111827',
          navyElevated: '#161F30',
          navyBorder: '#1F2D42',
          teal: '#0D7A72',
          tealHover: '#0B665F',
          tealBright: '#14B8A6',
        },
        clinical: {
          50: '#f0fdfa',
          100: '#ccfbf1',
          200: '#99f6e4',
          300: '#5eead4',
          400: '#2dd4bf',
          500: '#14b8a6',
          600: '#0d7a72',
          700: '#0f766e',
          800: '#115e59',
          900: '#134e4a',
        },
      },
      keyframes: {
        fadeUp: {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        panelIn: {
          '0%': { opacity: '0', transform: 'translateX(12px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        scaleIn: {
          '0%': { opacity: '0', transform: 'scale(0.97)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        typingPulse: {
          '0%, 80%, 100%': { opacity: '0.25', transform: 'scale(0.85)' },
          '40%': { opacity: '1', transform: 'scale(1)' },
        },
      },
      animation: {
        fadeUp: 'fadeUp 220ms cubic-bezier(0.16, 1, 0.3, 1) forwards',
        panelIn: 'panelIn 240ms cubic-bezier(0.16, 1, 0.3, 1) forwards',
        scaleIn: 'scaleIn 180ms cubic-bezier(0.16, 1, 0.3, 1) forwards',
        typingDot1: 'typingPulse 1.2s infinite ease-in-out 0ms',
        typingDot2: 'typingPulse 1.2s infinite ease-in-out 180ms',
        typingDot3: 'typingPulse 1.2s infinite ease-in-out 360ms',
      },
    },
  },
  plugins: [],
}
