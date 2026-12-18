// D3 renderer for the expanded benchmark plate. Step 2 scaffold: paper,
// masthead, title and a small D3 bar plate. The full design lands in Step 3.
import * as d3 from 'd3';
import { JSDOM } from 'jsdom';
import {
  CANVAS,
  COLORS,
  FONT_FAMILIES,
  fontFaceCss,
  formatCount,
  formatCurrency,
  formatDecimal,
  formatPercent,
} from './theme.mjs';

const { width: WIDTH, height: HEIGHT, margin: MARGIN } = CANVAS;
const CONTENT_WIDTH = WIDTH - MARGIN * 2;

function addText(parent, attrs, value) {
  const node = parent.append('text');
  for (const [name, val] of Object.entries(attrs)) {
    node.attr(name, val);
  }
  node.text(value);
  return node;
}

export function renderExpandedBenchmarks(data) {
  if (!data || data.schema_version !== 1 || !data.totals || !Array.isArray(data.agreements)) {
    throw new Error('Unsupported benchmark dataset');
  }

  const { totals, provenance, run_date: runDate } = data;
  const agreementCount = data.agreements.length;

  const dom = new JSDOM('<!DOCTYPE html><html><body></body></html>');
  const { document } = dom.window;
  const svgEl = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  document.body.appendChild(svgEl);

  const root = d3
    .select(svgEl)
    .attr('xmlns', 'http://www.w3.org/2000/svg')
    .attr('viewBox', `0 0 ${WIDTH} ${HEIGHT}`)
    .attr('width', WIDTH)
    .attr('height', HEIGHT)
    .attr('role', 'img')
    .attr('aria-labelledby', 'chart-title chart-desc');

  root
    .append('title')
    .attr('id', 'chart-title')
    .text('Rulebook expanded 20-agreement SEC benchmark');
  root
    .append('desc')
    .attr('id', 'chart-desc')
    .text(
      `Expanded ${runDate} SEC benchmark: ${agreementCount} public MSAs, ` +
        `${formatCount(totals.words)} words and ${formatCount(totals.edits)} edits. ` +
        'Simulated single-agent grading against the pinned cold-start playbook, not lawyer verdicts.',
    );
  root.append('style').text(`${fontFaceCss()}\n`);

  root
    .append('rect')
    .attr('class', 'paper')
    .attr('x', 0)
    .attr('y', 0)
    .attr('width', WIDTH)
    .attr('height', HEIGHT)
    .attr('fill', COLORS.paper);

  // Masthead
  const masthead = root.append('g').attr('class', 'masthead');
  addText(
    masthead,
    {
      x: MARGIN,
      y: 90,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 20,
      'font-weight': 500,
      'letter-spacing': 2,
      fill: COLORS.ink,
    },
    'RULEBOOK',
  );
  masthead
    .append('line')
    .attr('x1', MARGIN + 126)
    .attr('x2', MARGIN + 150)
    .attr('y1', 84)
    .attr('y2', 84)
    .attr('stroke', COLORS.rule)
    .attr('stroke-width', 1);
  addText(
    masthead,
    {
      x: MARGIN + 166,
      y: 90,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 20,
      'font-weight': 400,
      'letter-spacing': 2,
      fill: COLORS.graphite,
    },
    'PUBLIC BENCHMARK',
  );
  const meta = [
    `${agreementCount} SEC MSAs`,
    `${formatCount(totals.words)} WORDS`,
    `${formatCount(totals.edits)} EDITS`,
    runDate,
  ].join(' \u00B7 ');
  addText(
    masthead,
    {
      x: WIDTH - MARGIN,
      y: 90,
      'text-anchor': 'end',
      'font-family': FONT_FAMILIES.mono,
      'font-size': 18,
      'font-weight': 400,
      'letter-spacing': 1.6,
      fill: COLORS.graphite,
    },
    meta,
  );
  masthead
    .append('line')
    .attr('x1', MARGIN)
    .attr('x2', WIDTH - MARGIN)
    .attr('y1', 120)
    .attr('y2', 120)
    .attr('stroke', COLORS.rule)
    .attr('stroke-width', 1);

  // Title block
  const titleBlock = root.append('g').attr('class', 'title-block');
  const headline = titleBlock
    .append('text')
    .attr('x', MARGIN)
    .attr('y', 218)
    .attr('font-family', FONT_FAMILIES.display)
    .attr('font-size', 64)
    .attr('font-weight', 600)
    .attr('letter-spacing', -1)
    .attr('fill', COLORS.ink);
  headline.append('tspan').text('Twenty public MSAs, ');
  headline
    .append('tspan')
    .attr('font-style', 'italic')
    .attr('fill', COLORS.redline)
    .text('every edit graded.');

  addText(
    titleBlock,
    {
      x: MARGIN,
      y: 274,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 24,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    `The expanded ${runDate} SEC benchmark against the pinned cold-start playbook.`,
  );
  addText(
    titleBlock,
    {
      x: MARGIN,
      y: 308,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 24,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'Grades are simulated single-agent checks against the playbook, not lawyer verdicts.',
  );

  // Totals bars (D3 scales and selections)
  addText(
    root,
    {
      x: MARGIN,
      y: 400,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 18,
      'font-weight': 500,
      'letter-spacing': 1.8,
      fill: COLORS.graphite,
    },
    'BENCHMARK TOTALS',
  );

  const stats = [
    { key: 'edits', label: 'Edits', value: totals.edits, fill: COLORS.ink },
    {
      key: 'favourable_untouched',
      label: 'Favourable clauses untouched',
      value: totals.favourable_untouched,
      fill: COLORS.redline,
    },
  ];

  const chartTop = 436;
  const chartHeight = 176;
  const labelColumnWidth = 430;
  const valueColumnWidth = 150;
  const barMaxWidth = CONTENT_WIDTH - labelColumnWidth - valueColumnWidth;

  const y = d3
    .scaleBand()
    .domain(stats.map((d) => d.key))
    .range([0, chartHeight])
    .padding(0.34);
  const x = d3
    .scaleLinear()
    .domain([0, d3.max(stats, (d) => d.value)])
    .nice()
    .range([0, barMaxWidth]);

  const chart = root
    .append('g')
    .attr('class', 'totals-bars')
    .attr('transform', `translate(${MARGIN}, ${chartTop})`);

  chart
    .append('line')
    .attr('x1', labelColumnWidth)
    .attr('x2', labelColumnWidth)
    .attr('y1', 0)
    .attr('y2', chartHeight)
    .attr('stroke', COLORS.rule)
    .attr('stroke-width', 1);
  chart
    .append('line')
    .attr('x1', 0)
    .attr('x2', CONTENT_WIDTH)
    .attr('y1', chartHeight)
    .attr('y2', chartHeight)
    .attr('stroke', COLORS.ruleSoft)
    .attr('stroke-width', 1);

  const rowHeight = y.bandwidth();
  const labelBaseline = rowHeight / 2 + 9;
  const valueBaseline = rowHeight / 2 + 10;

  const rows = chart
    .selectAll('g.stat-row')
    .data(stats, (d) => d.key)
    .join('g')
    .attr('class', 'stat-row')
    .attr('transform', (d) => `translate(0, ${y(d.key)})`);

  rows
    .append('text')
    .attr('x', 0)
    .attr('y', labelBaseline)
    .attr('font-family', FONT_FAMILIES.sans)
    .attr('font-size', 26)
    .attr('font-weight', 500)
    .attr('fill', COLORS.ink)
    .text((d) => d.label);

  rows
    .append('rect')
    .attr('x', labelColumnWidth)
    .attr('y', 0)
    .attr('width', (d) => x(d.value))
    .attr('height', rowHeight)
    .attr('rx', 2)
    .attr('fill', (d) => d.fill);

  rows
    .append('text')
    .attr('x', (d) => labelColumnWidth + x(d.value) + 16)
    .attr('y', valueBaseline)
    .attr('font-family', FONT_FAMILIES.sans)
    .attr('font-size', 28)
    .attr('font-weight', 600)
    .attr('fill', COLORS.ink)
    .text((d) => formatCount(d.value));

  addText(
    root,
    {
      x: MARGIN,
      y: 676,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 17,
      'font-weight': 400,
      'letter-spacing': 1.2,
      fill: COLORS.soft,
    },
    [
      `LIST COST ${formatCurrency(totals.list_cost_per_agreement_usd)} PER AGREEMENT`,
      `${formatDecimal(totals.edits_per_10k_words, 1)} EDITS PER 10K WORDS`,
      `GOOD SHARE ${formatPercent(totals.grade_counts.Good, totals.edits, 1)}`,
    ].join(' \u00B7 '),
  );

  // Footer
  const footer = root.append('g').attr('class', 'footer');
  footer
    .append('line')
    .attr('x1', MARGIN)
    .attr('x2', WIDTH - MARGIN)
    .attr('y1', 1000)
    .attr('y2', 1000)
    .attr('stroke', COLORS.rule)
    .attr('stroke-width', 1);
  addText(
    footer,
    {
      x: MARGIN,
      y: 1036,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 18,
      'font-weight': 400,
      'letter-spacing': 1.4,
      fill: COLORS.graphite,
    },
    'SIMULATED SINGLE-AGENT GRADING. NOT LAWYER VERDICTS.',
  );
  addText(
    footer,
    {
      x: WIDTH - MARGIN,
      y: 1036,
      'text-anchor': 'end',
      'font-family': FONT_FAMILIES.mono,
      'font-size': 18,
      'font-weight': 400,
      'letter-spacing': 1.4,
      fill: COLORS.graphite,
    },
    `${provenance.provider.toUpperCase()} ${provenance.model.toUpperCase()} \u00B7 ` +
      `REASONING ${provenance.reasoning_effort.toUpperCase()} \u00B7 ${runDate}`,
  );

  const serializer = new dom.window.XMLSerializer();
  const svg = serializer.serializeToString(svgEl);
  dom.window.close();
  return `<?xml version="1.0" encoding="UTF-8"?>\n${svg}\n`;
}
