/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        brand: { 50: '#eef4ff', 100: '#dbe7ff', 200: '#bfd3ff', 300: '#93b4fd', 400: '#608dfa', 500: '#3b6af5', 600: '#2550ea', 700: '#1d3fd7', 800: '#1e35ae', 900: '#1e3289' },
        ink: { 950: '#0b1220', 900: '#111a2e', 800: '#1a2540' },
      },
      fontFamily: { sans: ['Inter', 'ui-sans-serif', 'system-ui', 'Segoe UI', 'Roboto', 'sans-serif'] },
      boxShadow: { card: '0 1px 2px rgba(16,24,40,.06), 0 1px 3px rgba(16,24,40,.08)' },
    },
  },
  plugins: [],
}
