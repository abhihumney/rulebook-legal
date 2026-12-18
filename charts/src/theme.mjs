// Brand tokens, font embedding and deterministic formatters for the chart.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const FONTS_DIR = fileURLToPath(new URL('../fonts/', import.meta.url));

export const COLORS = Object.freeze({
  paper: '#F5F0E6',
  paperPanel: '#F9F5EC',
  paperDeep: '#ECE5D6',
  ink: '#111110',
  inkSoft: '#171614',
  graphite: '#57534B',
  soft: '#8B857A',
  rule: 'rgba(17,17,16,0.13)',
  ruleSoft: 'rgba(17,17,16,0.08)',
  redline: '#E8432B',
  redDeep: '#C2331E',
});

export const GRADE_FILLS = Object.freeze({
  Good: '#111110',
  Okay: '#B9AF9D',
  Bad: '#E8432B',
  Harmful: '#7A1A10',
});

export const FONT_FAMILIES = Object.freeze({
  display: 'Fraunces',
  sans: 'Geist',
  mono: 'Geist Mono',
});

export const CANVAS = Object.freeze({
  width: 1600,
  height: 1200,
  margin: 72,
  pngWidth: 2400,
});

// Variable woff2 cuts embedded in the SVG as base64 @font-face rules.
const EMBEDDED_FONTS = [
  { family: 'Geist', style: 'normal', weight: '100 900', file: 'geist-latin.woff2' },
  { family: 'Geist Mono', style: 'normal', weight: '100 900', file: 'geist-mono-latin.woff2' },
  { family: 'Fraunces', style: 'normal', weight: '100 900', file: 'fraunces-latin-normal.woff2' },
  { family: 'Fraunces', style: 'italic', weight: '100 900', file: 'fraunces-latin-italic.woff2' },
];

// Static TTF cuts for resvg. resvg-js 2.6.2 (fontdb) cannot parse woff2 and
// does not apply variable weight axes, so rasterization uses these instances.
const RASTER_FONT_FILES = [
  'raster/geist-400.ttf',
  'raster/geist-500.ttf',
  'raster/geist-600.ttf',
  'raster/geist-mono-400.ttf',
  'raster/geist-mono-500.ttf',
  'raster/fraunces-600.ttf',
  'raster/fraunces-600-italic.ttf',
];

export function fontFaceCss(families = null) {
  const wanted = families ? new Set(families) : null;
  return EMBEDDED_FONTS.filter(({ family }) => !wanted || wanted.has(family))
    .map(({ family, style, weight, file }) => {
      const data = readFileSync(path.join(FONTS_DIR, file)).toString('base64');
      return [
        '@font-face {',
        `  font-family: '${family}';`,
        `  font-style: ${style};`,
        `  font-weight: ${weight};`,
        `  src: url(data:font/woff2;base64,${data}) format('woff2');`,
        '}',
      ].join('\n');
    })
    .join('\n');
}

export function rasterFontFiles() {
  return RASTER_FONT_FILES.map((relative) => path.join(FONTS_DIR, relative));
}

export function formatCount(value) {
  const rounded = Math.round(Number(value));
  const sign = rounded < 0 ? '-' : '';
  return sign + String(Math.abs(rounded)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

export function formatDecimal(value, digits = 1) {
  return Number(value).toFixed(digits);
}

export function formatPercent(part, total, digits = 1) {
  if (!Number.isFinite(Number(part)) || !Number.isFinite(Number(total)) || Number(total) === 0) {
    return `${(0).toFixed(digits)}%`;
  }
  return `${((Number(part) / Number(total)) * 100).toFixed(digits)}%`;
}

export function formatCurrency(amount, digits = 2) {
  const value = Number(amount);
  const sign = value < 0 ? '-' : '';
  return `${sign}$${Math.abs(value).toFixed(digits)}`;
}

// Rough deterministic width estimate. jsdom has no layout engine, so layout
// code can use this to flag text that is likely to overflow a column.
export function estimateTextWidth(text, { fontSize = 16, family = FONT_FAMILIES.sans } = {}) {
  const factor =
    family === FONT_FAMILIES.mono ? 0.6 : family === FONT_FAMILIES.display ? 0.5 : 0.55;
  return String(text).length * fontSize * factor;
}
