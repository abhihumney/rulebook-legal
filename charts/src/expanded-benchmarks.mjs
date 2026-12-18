// D3 renderer for the expanded benchmark plate.
// Layout and tokens follow section 4 of the implementation plan: warm paper,
// editorial type, hairline rules, one redline accent, deterministic output.
import * as d3 from 'd3';
import { JSDOM } from 'jsdom';
import {
  CANVAS,
  COLORS,
  FONT_FAMILIES,
  GRADE_FILLS,
  fontFaceCss,
  formatCount,
  formatCurrency,
  formatDecimal,
  formatPercent,
  estimateTextWidth,
} from './theme.mjs';

const { width: WIDTH, height: HEIGHT, margin: MARGIN } = CANVAS;
const CONTENT_WIDTH = WIDTH - MARGIN * 2;
const RIGHT_X = 568;
const LEFT_WIDTH = 464;

const DOT_COLUMNS = 52;
const DOT_ROWS = 30;
const DOT_CELL = 5.98;
const DOT_GAP = 3;
const HARMFUL_FEATURE_INDEX = 52 * 12 + 43;

const TABLE_ROW_HEIGHT = 26.5;
const BAR_X = 770;
const BAR_WIDTH = 280;
const EDITS_X = 1116;
const PER_10K_X = 1212;
const COST_X = 1322;
const VERDICT_X = 1338;

function r1(value) {
  return String(Math.round(value * 10) / 10);
}

function r2(value) {
  return String(Math.round(value * 100) / 100);
}

function addText(parent, attrs, value) {
  const node = parent.append('text');
  for (const [name, val] of Object.entries(attrs)) {
    node.attr(name, val);
  }
  if (value !== undefined) {
    node.text(value);
  }
  return node;
}

function addLine(parent, { x1, x2, y1, y2, stroke, width = 1 }) {
  return parent
    .append('line')
    .attr('x1', r1(x1))
    .attr('x2', r1(x2))
    .attr('y1', r1(y1))
    .attr('y2', r1(y2))
    .attr('stroke', stroke)
    .attr('stroke-width', width);
}

function compareLabels(a, b) {
  if (a < b) return -1;
  if (a > b) return 1;
  return 0;
}

function sortAgreements(agreements) {
  return [...agreements].sort(
    (a, b) =>
      b.edits_per_10k_words - a.edits_per_10k_words ||
      b.words - a.words ||
      compareLabels(a.label, b.label),
  );
}

function mulberry32(seed) {
  let state = seed | 0;
  return function next() {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function buildDotField(data) {
  const grades = data.grades;
  const cells = [];
  for (const grade of grades) {
    const count = data.totals.grade_counts[grade];
    for (let i = 0; i < count; i += 1) {
      cells.push(grade);
    }
  }
  if (cells.length !== data.totals.edits) {
    throw new Error('Grade counts do not sum to total edits');
  }
  const capacity = DOT_COLUMNS * DOT_ROWS;
  if (cells.length > capacity) {
    throw new Error('Dot grid is too small for the edit count');
  }
  const random = mulberry32(20261212);
  for (let i = cells.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1));
    [cells[i], cells[j]] = [cells[j], cells[i]];
  }
  const harmfulIndex = cells.indexOf('Harmful');
  if (harmfulIndex !== -1) {
    [cells[harmfulIndex], cells[HARMFUL_FEATURE_INDEX]] = [
      cells[HARMFUL_FEATURE_INDEX],
      cells[harmfulIndex],
    ];
  }
  const byGrade = new Map(grades.map((grade) => [grade, []]));
  cells.forEach((grade, index) => {
    const col = index % DOT_COLUMNS;
    const row = Math.floor(index / DOT_COLUMNS);
    byGrade.get(grade).push({
      x: MARGIN + col * (DOT_CELL + DOT_GAP),
      y: 0 + row * (DOT_CELL + DOT_GAP),
    });
  });
  return byGrade;
}

function verdictColor(verdict) {
  if (verdict === 'Send after verification') return COLORS.graphite;
  return COLORS.ink;
}

function addVerdictMarker(parent, verdict, cx, cy, radius = 4.5) {
  if (verdict === 'Send after fixes') {
    parent
      .append('circle')
      .attr('cx', r1(cx))
      .attr('cy', r1(cy))
      .attr('r', radius)
      .attr('fill', COLORS.ink);
  } else if (verdict === 'Rework') {
    parent
      .append('circle')
      .attr('cx', r1(cx))
      .attr('cy', r1(cy))
      .attr('r', radius)
      .attr('fill', COLORS.redline);
  } else if (verdict === 'Send after verification') {
    parent
      .append('circle')
      .attr('cx', r1(cx))
      .attr('cy', r1(cy))
      .attr('r', r1(radius - 0.5))
      .attr('fill', 'none')
      .attr('stroke', COLORS.graphite)
      .attr('stroke-width', 1.5);
  }
}

function wrapText(text, maxWidth, fontSize, family) {
  const words = String(text).split(/\s+/).filter(Boolean);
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

export function renderExpandedBenchmarks(data) {
  if (!data || data.schema_version !== 1 || !data.totals || !Array.isArray(data.agreements)) {
    throw new Error('Unsupported benchmark dataset');
  }

  const { totals, provenance, run_date: runDate } = data;
  const agreementCount = data.agreements.length;
  const sortedAgreements = sortAgreements(data.agreements);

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

  // ---------------------------------------------------------------- masthead
  const masthead = root.append('g').attr('class', 'masthead');
  addText(
    masthead,
    {
      x: MARGIN,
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
    x1: 200,
    x2: 200,
    y1: 50,
    y2: 70,
    stroke: COLORS.rule,
  });
  addText(
    masthead,
    {
      x: 218,
      y: 66,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 17,
      'font-weight': 400,
      'letter-spacing': 2,
      fill: COLORS.graphite,
    },
    'PUBLIC BENCHMARK',
  );
  const meta = [
    `${formatCount(totals.agreements)} SEC MSAs`,
    `${formatCount(totals.words)} WORDS`,
    `${formatCount(totals.edits)} EDITS`,
    runDate,
  ].join(' \u00B7 ');
  addText(
    masthead,
    {
      x: WIDTH - MARGIN,
      y: 66,
      'text-anchor': 'end',
      'font-family': FONT_FAMILIES.mono,
      'font-size': 16,
      'font-weight': 400,
      'letter-spacing': 1.3,
      fill: COLORS.graphite,
    },
    meta,
  );
  addLine(masthead, {
    x1: MARGIN,
    x2: WIDTH - MARGIN,
    y1: 88,
    y2: 88,
    stroke: COLORS.rule,
  });

  // ------------------------------------------------------------- title block
  const titleBlock = root.append('g').attr('class', 'title-block');
  const headline = titleBlock
    .append('text')
    .attr('x', MARGIN)
    .attr('y', 164)
    .attr('font-family', FONT_FAMILIES.display)
    .attr('font-size', 64)
    .attr('font-weight', 600)
    .attr('letter-spacing', -1.2)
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
      y: 206,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 22,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    `The expanded ${runDate} SEC benchmark against the pinned cold-start playbook.`,
  );
  addText(
    titleBlock,
    {
      x: MARGIN,
      y: 236,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 22,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'Grades are simulated single-agent checks against the playbook, not lawyer verdicts.',
  );

  // --------------------------------------------------------------- stat rule
  const STAT_TOP = 264;
  const STAT_BOTTOM = 382;
  const statBand = root.append('g').attr('class', 'stat-rule');
  addLine(statBand, {
    x1: MARGIN,
    x2: WIDTH - MARGIN,
    y1: STAT_TOP,
    y2: STAT_TOP,
    stroke: COLORS.rule,
  });
  addLine(statBand, {
    x1: MARGIN,
    x2: WIDTH - MARGIN,
    y1: STAT_BOTTOM,
    y2: STAT_BOTTOM,
    stroke: COLORS.rule,
  });

  const columnWidth = CONTENT_WIDTH / 5;
  for (let i = 1; i < 5; i += 1) {
    const dividerX = MARGIN + i * columnWidth;
    addLine(statBand, {
      x1: dividerX,
      x2: dividerX,
      y1: STAT_TOP,
      y2: STAT_BOTTOM,
      stroke: COLORS.rule,
    });
  }

  const statItems = [
    {
      figure: formatCurrency(totals.list_cost_per_agreement_usd, 2),
      label: 'list cost per agreement',
      sub: `${formatCurrency(totals.list_cost_usd, 2)} for all twenty`,
    },
    {
      figure: formatCount(totals.batches_completed),
      denom: ` / ${formatCount(totals.batches_total)}`,
      label: 'API batches completed',
      sub: 'one capacity timeout',
    },
    {
      figure: formatCount(totals.all_invariants_pass_agreements),
      denom: ` / ${formatCount(totals.agreements)}`,
      label: 'passed all four invariants',
      sub: 'checked before every save',
    },
    {
      figure: formatCount(totals.favourable_untouched),
      label: 'favourable clauses untouched',
      sub: 'no collateral edits',
    },
    {
      figure: formatDecimal(totals.edits_per_10k_words, 1),
      label: 'edits per 10,000 words',
      sub: `${formatCount(totals.edits)} edits total`,
    },
  ];

  const statColumns = statBand
    .selectAll('g.stat')
    .data(statItems)
    .join('g')
    .attr('class', 'stat')
    .attr('transform', (d, i) => `translate(${r1(MARGIN + i * columnWidth + (i === 0 ? 0 : 24))}, 0)`);

  statColumns.each(function renderStat(d) {
    const col = d3.select(this);
    const figure = addText(
      col,
      {
        x: 0,
        y: 318,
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
        y: 348,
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
        y: 371,
        'font-family': FONT_FAMILIES.mono,
        'font-size': 16.5,
        'font-weight': 400,
        fill: COLORS.graphite,
      },
      d.sub,
    );
  });

  // ------------------------------------------------------------ section labels
  addText(
    root,
    {
      x: MARGIN,
      y: 430,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 18,
      'font-weight': 500,
      'letter-spacing': 2,
      fill: COLORS.ink,
    },
    'EDIT QUALITY',
  );
  addText(
    root,
    {
      x: RIGHT_X,
      y: 430,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 18,
      'font-weight': 500,
      'letter-spacing': 2,
      fill: COLORS.ink,
    },
    'BY AGREEMENT',
  );

  // ------------------------------------------------------ left: edit quality
  const left = root.append('g').attr('class', 'edit-quality');

  const GRID_Y = 452;
  const dotGrid = left
    .append('g')
    .attr('class', 'dot-field')
    .attr('transform', `translate(0, ${GRID_Y})`);
  const dotsByGrade = buildDotField(data);
  for (const grade of data.grades) {
    const gradeGroup = dotGrid
      .append('g')
      .attr('class', `dots-${grade.toLowerCase()}`)
      .attr('fill', GRADE_FILLS[grade]);
    gradeGroup
      .selectAll('rect')
      .data(dotsByGrade.get(grade))
      .join('rect')
      .attr('class', 'mark')
      .attr('x', (d) => r2(d.x))
      .attr('y', (d) => r2(d.y))
      .attr('width', DOT_CELL)
      .attr('height', DOT_CELL)
      .attr('rx', 1);
  }

  // Legend (2 x 2)
  const legend = left.append('g').attr('class', 'grade-legend');
  const legendPositions = [
    { x: MARGIN, y: 748 },
    { x: 320, y: 748 },
    { x: MARGIN, y: 780 },
    { x: 320, y: 780 },
  ];
  data.grades.forEach((grade, index) => {
    const pos = legendPositions[index];
    const count = totals.grade_counts[grade];
    const entry = legend
      .append('g')
      .attr('class', 'legend-entry')
      .attr('transform', `translate(${pos.x}, ${pos.y})`);
    entry
      .append('rect')
      .attr('x', 0)
      .attr('y', -12)
      .attr('width', 13)
      .attr('height', 13)
      .attr('rx', 1)
      .attr('fill', GRADE_FILLS[grade]);
    addText(
      entry,
      {
        x: 22,
        y: 0,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 500,
        fill: COLORS.ink,
      },
      grade,
    );
    addText(
      entry,
      {
        x: 142,
        y: 0,
        'text-anchor': 'end',
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      formatCount(count),
    );
    addText(
      entry,
      {
        x: 216,
        y: 0,
        'text-anchor': 'end',
        'font-family': FONT_FAMILIES.mono,
        'font-size': 17,
        'font-weight': 400,
        fill: COLORS.graphite,
      },
      formatPercent(count, totals.edits, 1),
    );
  });

  // Document verdicts block
  const verdictsBlock = left.append('g').attr('class', 'verdict-summary');
  addText(
    verdictsBlock,
    {
      x: MARGIN,
      y: 828,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 17,
      'font-weight': 500,
      'letter-spacing': 1.6,
      fill: COLORS.graphite,
    },
    'DOCUMENT VERDICTS',
  );
  const VERDICT_TOP = 840;
  const VERDICT_ROW = 30;
  const verdictRows = verdictsBlock
    .selectAll('g.verdict-row')
    .data(data.verdicts)
    .join('g')
    .attr('class', 'verdict-row')
    .attr('transform', (d, i) => `translate(0, ${VERDICT_TOP + i * VERDICT_ROW})`);

  verdictRows.each(function renderVerdict(verdict) {
    const row = d3.select(this);
    const count = totals.verdict_counts[verdict] ?? 0;
    const cy = VERDICT_ROW / 2;
    addVerdictMarker(row, verdict, MARGIN + 8, cy, 4.5);
    addText(
      row,
      {
        x: MARGIN + 26,
        y: cy + 6,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 500,
        fill: COLORS.ink,
      },
      verdict,
    );
    addText(
      row,
      {
        x: MARGIN + LEFT_WIDTH,
        y: cy + 6,
        'text-anchor': 'end',
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      formatCount(count),
    );
    addLine(row, {
      x1: MARGIN,
      x2: MARGIN + LEFT_WIDTH,
      y1: VERDICT_ROW,
      y2: VERDICT_ROW,
      stroke: COLORS.ruleSoft,
    });
  });
  addText(
    verdictsBlock,
    {
      x: MARGIN,
      y: VERDICT_TOP + VERDICT_ROW * 4 + 28,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 17,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'Simulated GC verdicts, not lawyer verdicts.',
  );

  // ------------------------------------------------- right: agreement ledger
  const ledger = root.append('g').attr('class', 'agreement-ledger');
  addText(
    ledger,
    {
      x: RIGHT_X,
      y: 452,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 17,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    "Rows sorted by edits per 10,000 words. Bar: share of each agreement's edits by simulated grade.",
  );

  const HEADER_Y = 486;
  const HEADER_RULE_Y = 498;
  const tableHeader = ledger.append('g').attr('class', 'ledger-header');
  const headerAttrs = {
    'font-family': FONT_FAMILIES.mono,
    'font-size': 18,
    'font-weight': 500,
    'letter-spacing': 0.4,
    fill: COLORS.graphite,
  };
  addText(tableHeader, { ...headerAttrs, x: 594, y: HEADER_Y }, 'AGREEMENT');
  addText(tableHeader, { ...headerAttrs, x: BAR_X, y: HEADER_Y }, 'GRADE MIX');
  addText(tableHeader, { ...headerAttrs, x: EDITS_X, y: HEADER_Y, 'text-anchor': 'end' }, 'EDITS');
  addText(
    tableHeader,
    { ...headerAttrs, x: PER_10K_X, y: HEADER_Y, 'text-anchor': 'end' },
    'PER 10K',
  );
  addText(
    tableHeader,
    { ...headerAttrs, x: COST_X, y: HEADER_Y, 'text-anchor': 'end' },
    'LIST COST',
  );
  addText(tableHeader, { ...headerAttrs, x: VERDICT_X, y: HEADER_Y }, 'VERDICT');
  addLine(tableHeader, {
    x1: RIGHT_X,
    x2: WIDTH - MARGIN,
    y1: HEADER_RULE_Y,
    y2: HEADER_RULE_Y,
    stroke: COLORS.rule,
  });

  const ROWS_TOP = 502;
  const grades = data.grades;
  const shareRows = sortedAgreements.map((d) => {
    const row = { slug: d.slug };
    for (const grade of grades) {
      row[grade] = d.edits > 0 ? d.grade_counts[grade] / d.edits : 0;
    }
    return row;
  });
  const stacked = d3.stack().keys(grades)(shareRows);
  const segmentsBySlug = new Map(sortedAgreements.map((d) => [d.slug, []]));
  stacked.forEach((layer, layerIndex) => {
    const grade = grades[layerIndex];
    layer.forEach((point) => {
      const span = point[1] - point[0];
      if (span <= 0) return;
      segmentsBySlug.get(point.data.slug).push({
        grade,
        start: point[0],
        end: point[1],
      });
    });
  });

  const yBand = d3
    .scaleBand()
    .domain(sortedAgreements.map((d) => d.slug))
    .range([0, TABLE_ROW_HEIGHT * sortedAgreements.length])
    .padding(0);
  const xShare = d3.scaleLinear().domain([0, 1]).range([BAR_X, BAR_X + BAR_WIDTH]);

  const rows = ledger
    .selectAll('g.agreement-row')
    .data(sortedAgreements, (d) => d.slug)
    .join('g')
    .attr('class', 'agreement-row')
    .attr('transform', (d) => `translate(0, ${r1(ROWS_TOP + yBand(d.slug))})`);

  rows.each(function renderRow(d) {
    const row = d3.select(this);
    const cy = TABLE_ROW_HEIGHT / 2;
    const textBaseline = cy + 6.5;

    if (d.verdict === 'Rework') {
      row
        .append('rect')
        .attr('x', RIGHT_X)
        .attr('y', r1(cy - 8))
        .attr('width', 3)
        .attr('height', 16)
        .attr('fill', COLORS.redline);
    }
    addVerdictMarker(row, d.verdict, 580, cy, 4.5);

    const label = d.slug === 'nsb-bootbarn-saas' ? `${d.label}\u2020` : d.label;
    addText(
      row,
      {
        x: 594,
        y: textBaseline,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18.5,
        'font-weight': 500,
        fill: COLORS.ink,
      },
      label,
    );

    const segments = segmentsBySlug.get(d.slug);
    const segGroup = row.append('g').attr('class', 'grade-mix');
    segGroup
      .selectAll('rect')
      .data(segments)
      .join('rect')
      .attr('x', (s) => r2(xShare(s.start)))
      .attr('y', r1(cy - 6))
      .attr('width', (s) => {
        const full = xShare(s.end) - xShare(s.start);
        const gap = s.end < 1 - 1e-9 ? 1.5 : 0;
        return r2(Math.max(full - gap, 0.5));
      })
      .attr('height', 12)
      .attr('rx', 1)
      .attr('fill', (s) => GRADE_FILLS[s.grade]);

    addText(
      row,
      {
        x: EDITS_X,
        y: textBaseline,
        'text-anchor': 'end',
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      formatCount(d.edits),
    );
    addText(
      row,
      {
        x: PER_10K_X,
        y: textBaseline,
        'text-anchor': 'end',
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      formatDecimal(d.edits_per_10k_words, 1),
    );
    addText(
      row,
      {
        x: COST_X,
        y: textBaseline,
        'text-anchor': 'end',
        'font-family': FONT_FAMILIES.sans,
        'font-size': 18,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      formatCurrency(d.list_cost_usd, 2),
    );
    addText(
      row,
      {
        x: VERDICT_X,
        y: textBaseline,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 17,
        'font-weight': 500,
        fill: verdictColor(d.verdict),
      },
      d.verdict,
    );

    addLine(row, {
      x1: RIGHT_X,
      x2: WIDTH - MARGIN,
      y1: TABLE_ROW_HEIGHT,
      y2: TABLE_ROW_HEIGHT,
      stroke: COLORS.ruleSoft,
    });
  });

  // ------------------------------------------------------------------ footer
  const FOOTER_RULE_Y = 1052;
  const footer = root.append('g').attr('class', 'footer');
  addLine(footer, {
    x1: MARGIN,
    x2: WIDTH - MARGIN,
    y1: FOOTER_RULE_Y,
    y2: FOOTER_RULE_Y,
    stroke: COLORS.rule,
  });

  const footerTextAttrs = {
    'font-family': FONT_FAMILIES.sans,
    'font-size': 17,
    'font-weight': 400,
    fill: COLORS.graphite,
  };
  const footerLineStep = 22;
  const footerTop = 1080;

  const disclaimerLines = [
    'Simulated single-agent grading against the pinned cold-start playbook.',
    'Not lawyer verdicts. Full per-document tables, defect patterns and limits:',
    `${provenance.source_docs[0]}.`,
  ];
  disclaimerLines.forEach((line, index) => {
    addText(
      footer,
      { ...footerTextAttrs, x: MARGIN, y: footerTop + index * footerLineStep },
      line,
    );
  });

  const providerLabel = provenance.provider.charAt(0).toUpperCase() + provenance.provider.slice(1);
  const provenanceText =
    `${providerLabel} ${provenance.model} \u00B7 reasoning ${provenance.reasoning_effort} \u00B7 ` +
    `${runDate} \u00B7 ${provenance.pricing}`;
  const provenanceLines = wrapText(
    provenanceText,
    WIDTH - MARGIN - 796,
    17,
    FONT_FAMILIES.sans,
  );
  provenanceLines.forEach((line, index) => {
    addText(
      footer,
      { ...footerTextAttrs, x: 796, y: footerTop + index * footerLineStep },
      line,
    );
  });

  const nsb = data.agreements.find((a) => a.slug === 'nsb-bootbarn-saas');
  const footnoteAttrs = {
    'font-family': FONT_FAMILIES.sans,
    'font-size': 17,
    'font-weight': 400,
    fill: COLORS.graphite,
  };
  addText(
    footer,
    { ...footnoteAttrs, x: MARGIN, y: 1152 },
    `\u2020 NSB/Boot Barn: one API batch skipped after a provider capacity timeout ` +
      `(${nsb.batches_completed}/${nsb.batches_total}).`,
  );
  addText(
    footer,
    { ...footnoteAttrs, x: MARGIN, y: 1174 },
    'Sabre/DXC: one inserted paragraph break (2,340 to 2,341) fails the strict corruption gate; ' +
      'the file still parses.',
  );

  const serializer = new dom.window.XMLSerializer();
  const svg = serializer.serializeToString(svgEl);
  dom.window.close();
  return `<?xml version="1.0" encoding="UTF-8"?>\n${svg}\n`;
}
