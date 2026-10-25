import type { Config } from 'tailwindcss';

// Semantic colors backed by the CSS variables in src/index.css.
const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: token('canvas'),
        surface: { DEFAULT: token('surface'), muted: token('surface-muted') },
        line: { DEFAULT: token('line'), muted: token('line-muted') },
        primary: token('primary'),
        secondary: token('secondary'),
        muted: token('muted'),
        accent: { DEFAULT: token('accent'), hover: token('accent-hover'), fg: token('accent-fg') },
        danger: { DEFAULT: token('danger'), hover: token('danger-hover'), fg: token('danger-fg') },
        success: token('success'),
        warning: token('warning'),
        ai: token('ai'),
      },
      fontFamily: {
        sans: ['-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Roboto', 'Helvetica', 'Arial', 'sans-serif'],
        serif: ['"Iowan Old Style"', '"Charter"', '"Bitstream Charter"', '"Sitka Text"', 'Cambria', 'Georgia', 'serif'],
      },
    },
  },
  plugins: [],
} satisfies Config;
