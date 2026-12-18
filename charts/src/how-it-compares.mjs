// D3 renderer for the "How it compares" plate: Rulebook vs paid legal-AI suites.
import { COLORS, FONT_FAMILIES } from './theme.mjs';
import {
  addLine,
  addText,
  drawMasthead,
  r1,
  serializePlate,
  startPlate,
  wrapText,
} from './editorial.mjs';

export const HOW_IT_COMPARES_SIZE = Object.freeze({ width: 1600, height: 1200 });

const { width: WIDTH, height: HEIGHT } = HOW_IT_COMPARES_SIZE;
const MARGIN = 72;
const RIGHT_EDGE = 1528;
const ROW_TOP = 372;

const LABEL_X = 72;
const LABEL_WIDTH = 212;
const RULEBOOK_X = 312;
const RULEBOOK_WIDTH = 552;
const PAID_X = 888;
const PAID_WIDTH = 640;

const ROW_SPECS = [
  { key: 'playbook', height: 140 },
  { key: 'word', height: 150 },
  { key: 'documents', height: 166 },
  { key: 'price', height: 212 },
];

function validate(data) {
  if (!data || data.schema_version !== 1 || !Array.isArray(data.rows)) {
    throw new Error('Unsupported comparison dataset');
  }
  const keys = data.rows.map((row) => row.key);
  const expected = ROW_SPECS.map((spec) => spec.key);
  if (keys.join(',') !== expected.join(',')) {
    throw new Error('Comparison dataset rows must be playbook, word, documents, price');
  }
  for (const row of data.rows) {
    for (const field of ['label', 'rulebook', 'paid']) {
      if (typeof row[field] !== 'string' || row[field].length === 0) {
        throw new Error(`Comparison row ${row.key} is missing ${field}`);
      }
    }
  }
  const price = data.rows.find((row) => row.key === 'price').price;
  for (const field of [
    'rulebook_figure',
    'rulebook_unit',
    'rulebook_sub',
    'paid_figure',
    'paid_unit',
    'paid_sub',
  ]) {
    if (typeof price?.[field] !== 'string' || price[field].length === 0) {
      throw new Error(`Comparison price row is missing ${field}`);
    }
  }
  if (typeof data.caveat !== 'string' || data.caveat.length === 0) {
    throw new Error('Comparison dataset is missing caveat');
  }
}

export function renderHowItCompares(data) {
  validate(data);
  const byKey = new Map(data.rows.map((row) => [row.key, row]));
  const rowsHeight = ROW_SPECS.reduce((total, spec) => total + spec.height, 0);

  const desc =
    'How Rulebook compares with paid legal-AI suites (Harvey, Spellbook, Legora class). ' +
    data.rows
      .map((row) => `${row.label}: Rulebook ${row.rulebook}; paid suites ${row.paid}.`)
      .join(' ') +
    ` ${data.caveat}`;

  const { dom, svgEl, root } = startPlate({
    width: WIDTH,
    height: HEIGHT,
    title: 'Rulebook compared with paid legal-AI suites',
    desc,
  });

  drawMasthead(root, {
    width: WIDTH,
    margin: MARGIN,
    leftLabel: 'HOW IT COMPARES',
    rightLabel: 'RULEBOOK VS PAID LEGAL-AI CLASS \u00B7 DEC 2026',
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
  headline.append('tspan').text('Built for one job, ');
  headline
    .append('tspan')
    .attr('font-style', 'italic')
    .attr('fill', COLORS.redline)
    .text('on your infrastructure.');

  addText(
    titleBlock,
    {
      x: MARGIN,
      y: 206,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 21,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'The paid class (Harvey, Spellbook, Legora) is strong at research, bulk review, and polished Word add-ins.',
  );
  addText(
    titleBlock,
    {
      x: MARGIN,
      y: 236,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 21,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'Rulebook does one job: turn past deals into a living playbook, then redline counterparty paper on your infrastructure.',
  );

  const header = root.append('g').attr('class', 'comparison-header');
  header
    .append('rect')
    .attr('x', RULEBOOK_X)
    .attr('y', 310)
    .attr('width', 14)
    .attr('height', 14)
    .attr('fill', COLORS.redline);
  addText(
    header,
    {
      x: RULEBOOK_X + 26,
      y: 324,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 19,
      'font-weight': 500,
      'letter-spacing': 2,
      fill: COLORS.ink,
    },
    'RULEBOOK',
  );
  addText(
    header,
    {
      x: RULEBOOK_X + RULEBOOK_WIDTH,
      y: 323,
      'text-anchor': 'end',
      'font-family': FONT_FAMILIES.mono,
      'font-size': 14.5,
      'font-weight': 400,
      'letter-spacing': 1.2,
      fill: COLORS.graphite,
    },
    'SELF-HOSTED \u00B7 APACHE-2.0',
  );
  addText(
    header,
    {
      x: PAID_X,
      y: 324,
      'font-family': FONT_FAMILIES.mono,
      'font-size': 19,
      'font-weight': 500,
      'letter-spacing': 2,
      fill: COLORS.graphite,
    },
    'PAID LEGAL-AI SUITES',
  );
  addText(
    header,
    {
      x: PAID_X,
      y: 348,
      'font-family': FONT_FAMILIES.sans,
      'font-size': 16,
      'font-weight': 400,
      fill: COLORS.graphite,
    },
    'Harvey / Spellbook / Legora class',
  );
  addLine(header, {
    x1: MARGIN,
    x2: RIGHT_EDGE,
    y1: 360,
    y2: 360,
    stroke: COLORS.rule,
  });

  root
    .append('rect')
    .attr('class', 'rulebook-panel')
    .attr('x', RULEBOOK_X)
    .attr('y', ROW_TOP)
    .attr('width', RULEBOOK_WIDTH)
    .attr('height', rowsHeight)
    .attr('fill', COLORS.paperPanel)
    .attr('stroke', COLORS.rule)
    .attr('stroke-width', 1);
  root
    .append('rect')
    .attr('class', 'rulebook-accent')
    .attr('x', RULEBOOK_X)
    .attr('y', ROW_TOP)
    .attr('width', 4)
    .attr('height', rowsHeight)
    .attr('fill', COLORS.redline);

  let rowTop = ROW_TOP;
  ROW_SPECS.forEach((spec, index) => {
    const row = byKey.get(spec.key);
    const labelAttrs = {
      'font-family': FONT_FAMILIES.display,
      'font-size': 26,
      'font-weight': 600,
      fill: COLORS.ink,
    };
    addText(
      root,
      {
        x: LABEL_X,
        y: rowTop + 34,
        'font-family': FONT_FAMILIES.mono,
        'font-size': 15,
        'font-weight': 500,
        fill: COLORS.soft,
      },
      String(index + 1).padStart(2, '0'),
    );
    const labelLines = wrapText(row.label, LABEL_WIDTH, 26, FONT_FAMILIES.display);
    labelLines.forEach((line, lineIndex) => {
      addText(root, { ...labelAttrs, x: LABEL_X, y: rowTop + 66 + lineIndex * 30 }, line);
    });

    if (spec.key === 'price') {
      const price = row.price;
      addText(
        root,
        {
          x: RULEBOOK_X + 28,
          y: rowTop + 60,
          'font-family': FONT_FAMILIES.sans,
          'font-size': 42,
          'font-weight': 600,
          'font-variant-numeric': 'tabular-nums',
          fill: COLORS.ink,
        },
        price.rulebook_figure,
      );
      addText(
        root,
        {
          x: RULEBOOK_X + 28,
          y: rowTop + 94,
          'font-family': FONT_FAMILIES.sans,
          'font-size': 19,
          'font-weight': 500,
          fill: COLORS.ink,
        },
        price.rulebook_unit,
      );
      addText(
        root,
        {
          x: RULEBOOK_X + 28,
          y: rowTop + 120,
          'font-family': FONT_FAMILIES.sans,
          'font-size': 16,
          'font-weight': 400,
          fill: COLORS.graphite,
        },
        price.rulebook_sub,
      );

      addText(
        root,
        {
          x: PAID_X + 20,
          y: rowTop + 60,
          'font-family': FONT_FAMILIES.sans,
          'font-size': 38,
          'font-weight': 600,
          'font-variant-numeric': 'tabular-nums',
          fill: COLORS.graphite,
        },
        price.paid_figure,
      );
      addText(
        root,
        {
          x: PAID_X + 20,
          y: rowTop + 94,
          'font-family': FONT_FAMILIES.sans,
          'font-size': 19,
          'font-weight': 500,
          fill: COLORS.graphite,
        },
        price.paid_unit,
      );
      addText(
        root,
        {
          x: PAID_X + 20,
          y: rowTop + 120,
          'font-family': FONT_FAMILIES.sans,
          'font-size': 16,
          'font-weight': 400,
          fill: COLORS.graphite,
        },
        price.paid_sub,
      );
    } else {
      const rulebookLines = wrapText(row.rulebook, RULEBOOK_WIDTH - 56, 20.5, FONT_FAMILIES.sans);
      rulebookLines.forEach((line, lineIndex) => {
        addText(
          root,
          {
            x: RULEBOOK_X + 28,
            y: rowTop + 56 + lineIndex * 29,
            'font-family': FONT_FAMILIES.sans,
            'font-size': 20.5,
            'font-weight': 500,
            fill: COLORS.ink,
          },
          line,
        );
      });
      const paidLines = wrapText(row.paid, PAID_WIDTH - 40, 20, FONT_FAMILIES.sans);
      paidLines.forEach((line, lineIndex) => {
        addText(
          root,
          {
            x: PAID_X + 20,
            y: rowTop + 56 + lineIndex * 28,
            'font-family': FONT_FAMILIES.sans,
            'font-size': 20,
            'font-weight': 400,
            fill: COLORS.graphite,
          },
          line,
        );
      });
    }

    addLine(root, {
      x1: MARGIN,
      x2: RIGHT_EDGE,
      y1: r1(rowTop + spec.height),
      y2: r1(rowTop + spec.height),
      stroke: COLORS.ruleSoft,
    });
    rowTop += spec.height;
  });

  const FOOTER_RULE_Y = 1078;
  addLine(root, {
    x1: MARGIN,
    x2: RIGHT_EDGE,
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
  const footerLines = wrapText(
    `${data.caveat} Where a row says not found, it means not found on public product pages in ` +
      'that search, not proof of absence.',
    1432,
    17,
  );
  footerLines.forEach((line, index) => {
    addText(root, { ...footerAttrs, x: MARGIN, y: 1106 + index * 24 }, line);
  });

  return serializePlate(dom, svgEl);
}
