// Shared editorial plate helpers for the README visualizations.
// Mirrors the warm-paper system in expanded-benchmarks.mjs without touching
// that plate's renderer or its byte-pinned output.
import * as d3 from 'd3';
import { JSDOM } from 'jsdom';
import { COLORS, FONT_FAMILIES, fontFaceCss, estimateTextWidth } from './theme.mjs';

export function r1(value) {
  return String(Math.round(value * 10) / 10);
}

export function r2(value) {
  return String(Math.round(value * 100) / 100);
}

export function addText(parent, attrs, value) {
  const node = parent.append('text');
  for (const [name, val] of Object.entries(attrs)) {
    node.attr(name, val);
  }
  if (value !== undefined) {
    node.text(value);
  }
  return node;
}

export function addLine(parent, { x1, x2, y1, y2, stroke, width = 1 }) {
  return parent
    .append('line')
    .attr('x1', r1(x1))
    .attr('x2', r1(x2))
    .attr('y1', r1(y1))
    .attr('y2', r1(y2))
    .attr('stroke', stroke)
    .attr('stroke-width', width);
}

export function wrapText(text, maxWidth, fontSize, family = FONT_FAMILIES.sans) {
  const words = String(text)
    .split(/\s+/)
    .filter(Boolean);
  const lines = [];
  let current = '';
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (current && estimateTextWidth(candidate, { fontSize, family }) > maxWidth) {
      lines.push(current);
      current = word;
    } else {
      current = candidate;
    }
  }
  if (current) lines.push(current);
  return lines;
}

export function startPlate({ width, height, title, desc, fonts }) {
  const dom = new JSDOM('<!DOCTYPE html><html><body></body></html>');
  const { document } = dom.window;
  const svgEl = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  document.body.appendChild(svgEl);

  const root = d3
    .select(svgEl)
    .attr('xmlns', 'http://www.w3.org/2000/svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('width', width)
    .attr('height', height)
    .attr('role', 'img')
    .attr('aria-labelledby', 'chart-title chart-desc');

  root.append('title').attr('id', 'chart-title').text(title);
  root.append('desc').attr('id', 'chart-desc').text(desc);
  root.append('style').text(`${fontFaceCss(fonts)}\n`);

  root
    .append('rect')
    .attr('class', 'paper')
    .attr('x', 0)
    .attr('y', 0)
    .attr('width', width)
    .attr('height', height)
    .attr('fill', COLORS.paper);

  return { dom, svgEl, root };
}

export function serializePlate(dom, svgEl) {
  const serializer = new dom.window.XMLSerializer();
  const svg = serializer.serializeToString(svgEl);
  dom.window.close();
  return `<?xml version="1.0" encoding="UTF-8"?>\n${svg}\n`;
}

export function drawMasthead(root, { width, margin, leftLabel, rightLabel }) {
  const masthead = root.append('g').attr('class', 'masthead');
  addText(
    masthead,
    {
      x: margin,
      y: 66,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 19,
      'font-weight': 500,
      'letter-spacing': 2.2,
      fill: COLORS.ink,
    },
    'RULEBOOK',
  );
  addLine(masthead, {
    x1: margin + 128,
    x2: margin + 128,
    y1: 50,
    y2: 70,
    stroke: COLORS.rule,
  });
  addText(
    masthead,
    {
      x: margin + 146,
      y: 66,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 17,
      'font-weight': 400,
      'letter-spacing': 2,
      fill: COLORS.graphite,
    },
    leftLabel,
  );
  addText(
    masthead,
    {
      x: width - margin,
      y: 66,
      'text-anchor': 'end',
      'font-family': FONT_FAMILIES.mono,
      'font-size': 16,
      'font-weight': 400,
      'letter-spacing': 1.3,
      fill: COLORS.graphite,
    },
    rightLabel,
  );
  addLine(masthead, {
    x1: margin,
    x2: width - margin,
    y1: 88,
    y2: 88,
    stroke: COLORS.rule,
  });
  return masthead;
}

export function drawStatBand(root, { width, margin, top = 264, bottom = 382, items }) {
  const statBand = root.append('g').attr('class', 'stat-rule');
  addLine(statBand, {
    x1: margin,
    x2: width - margin,
    y1: top,
    y2: top,
    stroke: COLORS.rule,
  });
  addLine(statBand, {
    x1: margin,
    x2: width - margin,
    y1: bottom,
    y2: bottom,
    stroke: COLORS.rule,
  });

  const columnWidth = (width - margin * 2) / items.length;
  for (let i = 1; i < items.length; i += 1) {
    const dividerX = margin + i * columnWidth;
    addLine(statBand, {
      x1: dividerX,
      x2: dividerX,
      y1: top,
      y2: bottom,
      stroke: COLORS.rule,
    });
  }

  const columns = statBand
    .selectAll('g.stat')
    .data(items)
    .join('g')
    .attr('class', 'stat')
    .attr(
      'transform',
      (d, i) => `translate(${r1(margin + i * columnWidth + (i === 0 ? 0 : 24))}, 0)`,
    );

  columns.each(function renderStat(d) {
    const col = d3.select(this);
    const figure = addText(
      col,
      {
        x: 0,
        y: top + 54,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 38,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      d.figure,
    );
    if (d.denom) {
      figure
        .append('tspan')
        .attr('font-family', FONT_FAMILIES.mono)
        .attr('font-size', 22)
        .attr('font-weight', 400)
        .attr('fill', COLORS.graphite)
        .text(d.denom);
    }
    addText(
      col,
      {
        x: 0,
        y: top + 84,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 500,
        fill: COLORS.ink,
      },
      d.label,
    );
    addText(
      col,
      {
        x: 0,
        y: top + 107,
        'font-family': FONT_FAMILIES.mono,
        'font-size': 16.5,
        'font-weight': 400,
        fill: COLORS.graphite,
      },
      d.sub,
    );
  });
  return statBand;
}
