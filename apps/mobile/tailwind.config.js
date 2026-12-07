/**
 * 화면 토큰 이름(docs/design/RULES.md). 값은 src/theme/tokens.ts와 같아야 한다(tokens.test.ts가 확인).
 * 화면에서는 임의 hex 대신 bg-grouped, text-secondary 같은 이름을 쓴다.
 */
const ios = {
  grouped: '#F2F2F7',
  surface: '#FFFFFF',
  label: '#000000',
  secondary: '#6C6C70',
  header: '#3A3A3C',
  tertiary: '#C7C7CC',
  separator: 'rgba(60,60,67,0.18)',
  accent: '#0066D6',
  'accent-fill': '#007AFF',
  'accent-soft': 'rgba(0,102,214,0.10)',
  danger: '#D70015',
  toggle: '#34C759',
  pill: '#E9E9EB',
  glass: 'rgba(255,255,255,0.72)',
};

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./app/**/*.{js,jsx,ts,tsx}', './src/**/*.{js,jsx,ts,tsx}'],
  presets: [require('nativewind/preset')],
  theme: {
    extend: {
      colors: ios,
      fontSize: {
        'large-title': ['34px', { lineHeight: '41px' }],
        body: ['17px', { lineHeight: '22px' }],
        sub: ['15px', { lineHeight: '20px' }],
        footnote: ['13px', { lineHeight: '18px' }],
        figure: ['22px', { lineHeight: '28px' }],
      },
      borderRadius: {
        group: '26px',
        sheet: '38px',
        pill: '7px',
      },
    },
  },
  plugins: [],
};
