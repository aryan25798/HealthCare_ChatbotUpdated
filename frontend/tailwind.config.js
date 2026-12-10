/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        serif: ['Newsreader', 'Georgia', 'Times New Roman', 'serif'],
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        ivory: '#F4F7F6',
        stoneWarm: '#EAF1EF',
        stoneBorder: '#D8E4E0',
        forest: {
          DEFAULT: '#17645C',
          hover: '#124F49',
          soft: '#EAF3F1',
          sage: '#247A70',
          bright: '#5FB8AD',
        },
        charcoal: {
          DEFAULT: '#162422',
          muted: '#485C58',
          subtle: '#6A7D79',
        },
        pine: {
          canvas: '#0D1514',
          surface: '#15201E',
          elevated: '#1C2B28',
          border: '#253834',
        },
        // Backwards-compatible aliases kept cohesive for /admin
        aegis: {
          canvas: '#F4F7F6',
          surface: '#FFFFFF',
          navy: '#0D1514',
          navySurface: '#15201E',
          navyElevated: '#1C2B28',
          navyBorder: '#253834',
          teal: '#17645C',
          tealHover: '#124F49',
          tealBright: '#5FB8AD',
        },
        clinical: {
          50: '#EAF3F1',
          100: '#CFE4DF',
          200: '#A4CEC5',
          300: '#74B5A9',
          400: '#5FB8AD',
          500: '#247A70',
          600: '#17645C',
          700: '#124F49',
          800: '#0E3D38',
          900: '#092B27',
        },
      },
      keyframes: {
        fadeUp: {
          '0%': { opacity: '0', transform: 'translateY(6px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        panelIn: {
          '0%': { opacity: '0', transform: 'translateX(12px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        scaleIn: {
          '0%': { opacity: '0', transform: 'scale(0.98)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        typingPulse: {
          '0%, 80%, 100%': { opacity: '0.28' },
          '40%': { opacity: '0.92' },
        },
      },
      animation: {
        fadeUp: 'fadeUp 200ms cubic-bezier(0.16, 1, 0.3, 1) forwards',
        panelIn: 'panelIn 220ms cubic-bezier(0.16, 1, 0.3, 1) forwards',
        scaleIn: 'scaleIn 160ms cubic-bezier(0.16, 1, 0.3, 1) forwards',
        typingDot1: 'typingPulse 1.3s infinite ease-in-out 0ms',
        typingDot2: 'typingPulse 1.3s infinite ease-in-out 200ms',
        typingDot3: 'typingPulse 1.3s infinite ease-in-out 400ms',
      },
    },
  },
  plugins: [],
}
