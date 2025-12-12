import type { Config } from 'tailwindcss';

const config: Config = {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        surface: 'var(--surface)',
        panel: 'var(--panel)',
        accent: 'var(--accent)',
        accentSoft: 'var(--accent-soft)',
        textPrimary: 'var(--text-primary)',
        textSecondary: 'var(--text-secondary)',
        success: '#3bd671',
        warning: '#f6c343',
        danger: '#ff5f56'
      },
      borderRadius: {
        xl: '16px',
        '2xl': '24px'
      },
      boxShadow: {
        glow: '0 20px 60px rgba(0,0,0,0.35)',
        panel: '0 10px 30px rgba(0,0,0,0.4)'
      },
      fontFamily: {
        display: ['Sora', 'Manrope', 'Inter', 'sans-serif'],
        body: ['Inter', 'Manrope', 'sans-serif']
      }
    }
  },
  plugins: []
};

export default config;
