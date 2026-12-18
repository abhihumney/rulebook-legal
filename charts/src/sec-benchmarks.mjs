// D3 renderer for the three-agreement Fortune 500 SEC benchmark plate.
import * as d3 from 'd3';
import { COLORS, FONT_FAMILIES, formatCount, formatCurrency, formatDecimal } from './theme.mjs';
import {
  addLine,
  addText,
  drawMasthead,
  drawStatBand,
  r1,
  r2,
  serializePlate,
  startPlate,
  wrapText,
} from './editorial.mjs';

export const SEC_BENCHMARKS_SIZE = Object.freeze({ width: 1600, height: 1136 });

const { width: WIDTH, height: HEIGHT } = SEC_BENCHMARKS_SIZE;
const MARGIN = 72;
const RIGHT_X = 720;
const ROW_HEIGHT = 166;
const ROWS_TOP = 504;

const COL_EDITS = { x: 720, barWidth: 120, valueX: 856 };
const COL_FAVOURABLE = { x: 958, barWidth: 120, valueX: 1094 };
const COL_COST = { x: 1200, barWidth: 96, valueX: 1310 };
const CORRUPTIONS_RIGHT = 1528;

function sumBy(rows, key) {
  return rows.reduce((total, row) => total + Number(row[key]), 0);
}

function validate(data) {
  if (!data || data.schema_version !== 1 || !Array.isArray(data.agreements)) {
    throw new Error('Unsupported SEC benchmark dataset');
  }
  if (data.agreements.length !== 3) {
    throw new Error('SEC benchmark plate expects three agreements');
  }
  for (const row of data.agreements) {
    if (!row.slug || !row.label || !row.rank || !row.deal_type || !row.size_detail) {
      throw new Error(`SEC benchmark row is incomplete: ${JSON.stringify(row)}`);
    }
    for (const key of [
      'words',
      'edits',
      'avg_diff',
      'favourable_untouched',
      'batches_completed',
      'batches_total',
      'run_cost_usd',
      'corruptions',
    ]) {
      if (!Number.isFinite(Number(row[key]))) {
        throw new Error(`SEC benchmark row ${row.slug} has non-numeric ${key}`);
      }
    }
  }
}

function addBarColumn(row, { column, value, max, fill, valueText }) {
  const scale = d3.scaleLinear().domain([0, max]).range([0, column.barWidth]);
  row
    .append('rect')
    .attr('class', 'bar-track')
    .attr('x', r1(column.x))
    .attr('y', 70)
    .attr('width', column.barWidth)
    .attr('height', 16)
    .attr('rx', 2)
    .attr('fill', COLORS.paperDeep);
  row
    .append('rect')
    .attr('class', 'bar-fill')
    .attr('x', r1(column.x))
    .attr('y', 70)
    .attr('width', r2(Math.max(scale(value), 0)))
    .attr('height', 16)
    .attr('rx', 2)
    .attr('fill', fill);
  addText(
    row,
    {
      x: column.valueX,
      y: 84,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 22,
      'font-weight': 600,
      'font-variant-numeric': 'tabular-nums',
      fill: COLORS.ink,
    },
    valueText,
  );
}

export function renderSecBenchmarks(data) {
  validate(data);
  const rows = data.agreements;
  const totals = {
    words: sumBy(rows, 'words'),
    edits: sumBy(rows, 'edits'),
    favourable: sumBy(rows, 'favourable_untouched'),
    batchesCompleted: sumBy(rows, 'batches_completed'),
    batchesTotal: sumBy(rows, 'batches_total'),
    cost: Math.round(rows.reduce((total, row) => total + Number(row.run_cost_usd), 0) * 1000) / 1000,
    corruptions: sumBy(rows, 'corruptions'),
  };

  const rowDescriptions = rows
    .map(
      (row) =>
        `${row.label} (${row.rank} ${row.deal_type}): ${formatCount(row.words)} words, ` +
        `${row.size_detail}, ${formatCount(row.edits)} edits, average diff ` +
        `${formatDecimal(row.avg_diff, 3)}, ${formatCount(row.favourable_untouched)} favourable ` +
        `clauses untouched, ${row.batches_completed} of ${row.batches_total} batches, run cost ` +
        `${formatCurrency(row.run_cost_usd, 3)}, ${formatCount(row.corruptions)} corruptions.`,
    )
    .join(' ');
  const desc =
    `Three public Fortune 500 SEC-filed master services agreements, verified end to end: ` +
    `${rowDescriptions} Totals: ${formatCount(totals.words)} words, ${formatCount(totals.edits)} ` +
    `edits, ${formatCount(totals.favourable)} favourable clauses untouched, ` +
    `${totals.batchesCompleted} of ${totals.batchesTotal} batches completed, ` +
    `${formatCurrency(totals.cost, 3)} total run cost, ${formatCount(totals.corruptions)} ` +
    `Word Track Changes corruptions. ${data.source_note}`;

  const { dom, svgEl, root } = startPlate({
    width: WIDTH,
    height: HEIGHT,
    title: 'Rulebook Fortune 500 SEC benchmark',
    desc,
  });

  drawMasthead(root, {
    width: WIDTH,
    margin: MARGIN,
    leftLabel: 'PUBLIC BENCHMARK',
    rightLabel:
      `${rows.length} SEC MSAs \u00B7 ${formatCount(totals.words)} WORDS \u00B7 ` +
      `${formatCount(totals.edits)} EDITS`,
  });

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
  headline.append('tspan').text('Fortune 500 paper, ');
  headline
    .append('tspan')
    .attr('font-style', 'italic')
    .attr('fill', COLORS.redline)
    .text('redlined clean.');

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
    'Verified end-to-end on public SEC-filed master services agreements.',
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
    'Historical maintainer runs. Word Track Changes corruptions: zero on all three.',
  );

  drawStatBand(root, {
    width: WIDTH,
    margin: MARGIN,
    items: [
      {
        figure: formatCount(totals.corruptions),
        label: 'Word Track Changes corruptions',
        sub: 'clean on all three',
      },
      {
        figure: formatCount(totals.batchesCompleted),
        denom: ` / ${formatCount(totals.batchesTotal)}`,
        label: 'API batches completed',
        sub: 'no failed batches',
      },
      {
        figure: formatCount(totals.favourable),
        label: 'favourable clauses untouched',
        sub: '16, 33 and 22',
      },
      {
        figure: formatCount(totals.edits),
        label: 'edits across three MSAs',
        sub: '81, 77 and 59 edits',
      },
      {
        figure: formatCurrency(totals.cost, 3),
        label: 'total run cost',
        sub: `${formatCurrency(totals.cost / rows.length, 3)} average each`,
      },
    ],
  });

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
    'BY AGREEMENT',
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
    'EDIT PROFILE',
  );
  addText(
    root,
    {
      x: RIGHT_X,
      y: 452,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 17,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'Bars scaled within each column.',
  );

  const headerAttrs = {
    'font-family': FONT_FAMILIES.mono,
    'font-size': 16.5,
    'font-weight': 500,
    'letter-spacing': 0.3,
    fill: COLORS.graphite,
  };
  const header = root.append('g').attr('class', 'profile-header');
  addText(header, { ...headerAttrs, x: COL_EDITS.x, y: 488 }, 'EDITS');
  addText(header, { ...headerAttrs, x: COL_FAVOURABLE.x, y: 488 }, 'FAVOURABLE UNTOUCHED');
  addText(header, { ...headerAttrs, x: COL_COST.x, y: 488 }, 'RUN COST');
  addText(header, { ...headerAttrs, x: CORRUPTIONS_RIGHT, y: 488, 'text-anchor': 'end' }, 'CORRUPTIONS');
  addLine(header, {
    x1: RIGHT_X,
    x2: CORRUPTIONS_RIGHT,
    y1: 500,
    y2: 500,
    stroke: COLORS.rule,
  });

  const maxEdits = d3.max(rows, (row) => Number(row.edits)) ?? 1;
  const maxFavourable = d3.max(rows, (row) => Number(row.favourable_untouched)) ?? 1;
  const maxCost = d3.max(rows, (row) => Number(row.run_cost_usd)) ?? 1;

  const rowGroups = root
    .append('g')
    .attr('class', 'agreement-rows')
    .selectAll('g.agreement-row')
    .data(rows, (row) => row.slug)
    .join('g')
    .attr('class', 'agreement-row')
    .attr('transform', (d, i) => `translate(0, ${r1(ROWS_TOP + i * ROW_HEIGHT)})`);

  rowGroups.each(function renderRow(d, index) {
    const row = d3.select(this);

    addText(
      row,
      {
        x: MARGIN,
        y: 40,
        'font-family': FONT_FAMILIES.mono,
        'font-size': 16,
        'font-weight': 500,
        fill: COLORS.soft,
      },
      String(index + 1).padStart(2, '0'),
    );
    addText(
      row,
      {
        x: 112,
        y: 42,
        'font-family': FONT_FAMILIES.display,
        'font-size': 31,
        'font-weight': 600,
        fill: COLORS.ink,
      },
      d.label,
    );
    addText(
      row,
      {
        x: 112,
        y: 72,
        'font-family': FONT_FAMILIES.mono,
        'font-size': 15,
        'font-weight': 500,
        'letter-spacing': 1.4,
        fill: COLORS.graphite,
      },
      `${d.rank.toUpperCase()} \u00B7 ${d.deal_type.toUpperCase()}`,
    );
    addText(
      row,
      {
        x: 112,
        y: 100,
        'font-family': FONT_FAMILIES.sans,
        'font-size': 17,
        'font-weight': 400,
        fill: COLORS.graphite,
      },
      `${formatCount(d.words)} words \u00B7 ${d.size_detail}`,
    );
    addText(
      row,
      {
        x: 112,
        y: 126,
        'font-family': FONT_FAMILIES.mono,
        'font-size': 14.5,
        'font-weight': 400,
        'letter-spacing': 0.3,
        fill: COLORS.graphite,
      },
      `AVG DIFF ${formatDecimal(d.avg_diff, 3)} \u00B7 BATCHES ` +
        `${d.batches_completed}/${d.batches_total}`,
    );

    addBarColumn(row, {
      column: COL_EDITS,
      value: Number(d.edits),
      max: maxEdits,
      fill: COLORS.ink,
      valueText: formatCount(d.edits),
    });
    addBarColumn(row, {
      column: COL_FAVOURABLE,
      value: Number(d.favourable_untouched),
      max: maxFavourable,
      fill: COLORS.graphite,
      valueText: formatCount(d.favourable_untouched),
    });
    addBarColumn(row, {
      column: COL_COST,
      value: Number(d.run_cost_usd),
      max: maxCost,
      fill: COLORS.redline,
      valueText: formatCurrency(d.run_cost_usd, 3),
    });

    const pillWidth = 52;
    const pillHeight = 30;
    row
      .append('rect')
      .attr('class', 'corruption-pill')
      .attr('x', CORRUPTIONS_RIGHT - pillWidth)
      .attr('y', 63)
      .attr('width', pillWidth)
      .attr('height', pillHeight)
      .attr('rx', 15)
      .attr('fill', COLORS.paperPanel)
      .attr('stroke', COLORS.rule)
      .attr('stroke-width', 1.2);
    addText(
      row,
      {
        x: CORRUPTIONS_RIGHT - pillWidth / 2,
        y: 85,
        'text-anchor': 'middle',
        'font-family': FONT_FAMILIES.sans,
        'font-size': 20,
        'font-weight': 600,
        'font-variant-numeric': 'tabular-nums',
        fill: COLORS.ink,
      },
      formatCount(d.corruptions),
    );

    addLine(row, {
      x1: MARGIN,
      x2: CORRUPTIONS_RIGHT,
      y1: ROW_HEIGHT,
      y2: ROW_HEIGHT,
      stroke: COLORS.ruleSoft,
    });
  });

  const FOOTER_RULE_Y = 1042;
  const footer = root.append('g').attr('class', 'footer');
  addLine(footer, {
    x1: MARGIN,
    x2: CORRUPTIONS_RIGHT,
    y1: FOOTER_RULE_Y,
    y2: FOOTER_RULE_Y,
    stroke: COLORS.rule,
  });

  const footerAttrs = {
    'font-family': FONT_FAMILIES.sans,
    'font-size': 17,
    'font-weight': 400,
    fill: COLORS.graphite,
  };
  const footerTop = 1068;
  const footerStep = 23;
  const leftLines = wrapText(
    `${data.source_note} Reproduce with scripts/eval_sec_msas.py; full methodology and limits: ` +
      'docs/EVALUATION_RESULTS.md.',
    780,
    17,
  );
  leftLines.forEach((line, index) => {
    addText(footer, { ...footerAttrs, x: MARGIN, y: footerTop + index * footerStep }, line);
  });
  const rightLines = wrapText(
    'Source: public Fortune 500 MSAs filed on SEC EDGAR. Word Track Changes corruptions are ' +
      'measured on every generated .docx.',
    640,
    17,
  );
  rightLines.forEach((line, index) => {
    addText(footer, { ...footerAttrs, x: 880, y: footerTop + index * footerStep }, line);
  });

  return serializePlate(dom, svgEl);
}
