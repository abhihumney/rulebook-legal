#!/usr/bin/env node
// Chart build CLI: datasets -> SVG (D3 + jsdom) -> PNG (resvg).
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Resvg } from '@resvg/resvg-js';
import { renderExpandedBenchmarks } from './src/expanded-benchmarks.mjs';
import { renderSecBenchmarks } from './src/sec-benchmarks.mjs';
import { renderHowItCompares } from './src/how-it-compares.mjs';
import { CANVAS, rasterFontFiles } from './src/theme.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..');
const DATA_DIR = path.join(HERE, 'data');
const DEFAULT_OUT_DIR = path.join(REPO_ROOT, 'docs', 'assets');

const PLATES = [
  {
    name: 'expanded-benchmarks',
    dataset: 'expanded-20msa-2026-12-12.json',
    render: renderExpandedBenchmarks,
  },
  {
    name: 'sec-benchmarks',
    dataset: 'sec-benchmarks.json',
    render: renderSecBenchmarks,
  },
  {
    name: 'how-it-compares',
    dataset: 'how-it-compares.json',
    render: renderHowItCompares,
  },
];

const USAGE = `Usage: node build.mjs [--out-dir <path>] [--check]

Options:
  --out-dir <path>  Write SVG and PNG files into <path> (default: docs/assets)
  --check           Render in memory and byte-compare against the files in
                    the output directory; exits non-zero on drift
  --help            Show this help
`;

function parseArgs(argv) {
  const options = { outDir: null, check: false, help: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--') {
      continue;
    } else if (arg === '--check') {
      options.check = true;
    } else if (arg === '--help' || arg === '-h') {
      options.help = true;
    } else if (arg === '--out-dir') {
      const value = argv[i + 1];
      if (!value || value.startsWith('--')) {
        throw new Error('--out-dir requires a path');
      }
      options.outDir = value;
      i += 1;
    } else if (arg.startsWith('--out-dir=')) {
      const value = arg.slice('--out-dir='.length);
      if (!value) {
        throw new Error('--out-dir requires a path');
      }
      options.outDir = value;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  return options;
}

function assertSvgHygiene(svg) {
  if (/<script[\s>]/i.test(svg)) {
    throw new Error('SVG must not contain a script element');
  }
  if (/\son[a-z]+\s*=/i.test(svg)) {
    throw new Error('SVG must not contain event handler attributes');
  }
  const urls = svg.match(/https?:\/\/[^\s"'<>)]+/g) ?? [];
  const external = urls.filter((url) => url !== 'http://www.w3.org/2000/svg');
  if (external.length > 0) {
    throw new Error(`SVG must not contain external URLs: ${external.join(', ')}`);
  }
  if (!svg.includes('src: url(data:font/woff2;base64,')) {
    throw new Error('SVG must embed its fonts as base64 data URIs');
  }
}

function renderPng(svgText) {
  const resvg = new Resvg(svgText, {
    fitTo: { mode: 'width', value: CANVAS.pngWidth },
    font: {
      fontFiles: rasterFontFiles(),
      loadSystemFonts: false,
      defaultFontFamily: 'Geist',
    },
    logLevel: 'error',
  });
  const rendered = resvg.render();
  return {
    buffer: rendered.asPng(),
    width: rendered.width,
    height: rendered.height,
  };
}

function displayPath(file) {
  const relative = path.relative(REPO_ROOT, file);
  return relative.startsWith('..') ? file : relative;
}

function readPngSize(buffer) {
  const signature = '89504e470d0a1a0a';
  if (buffer.subarray(0, 8).toString('hex') !== signature) {
    throw new Error('Invalid PNG signature');
  }
  return {
    width: buffer.readUInt32BE(16),
    height: buffer.readUInt32BE(20),
  };
}

function buildPlate(plate) {
  const data = JSON.parse(readFileSync(path.join(DATA_DIR, plate.dataset), 'utf8'));
  const svgText = plate.render(data);
  assertSvgHygiene(svgText);
  const svgBuffer = Buffer.from(svgText, 'utf8');
  const png = renderPng(svgText);
  const pngSize = readPngSize(png.buffer);
  if (pngSize.width !== CANVAS.pngWidth) {
    throw new Error(`${plate.name}: unexpected PNG width ${pngSize.width}`);
  }
  return { svgBuffer, pngBuffer: png.buffer, pngSize };
}

function main() {
  let options;
  try {
    options = parseArgs(process.argv.slice(2));
  } catch (error) {
    console.error(error.message);
    console.error(USAGE);
    process.exit(1);
  }
  if (options.help) {
    process.stdout.write(USAGE);
    return;
  }

  const outDir = path.resolve(options.outDir ?? DEFAULT_OUT_DIR);
  const built = PLATES.map((plate) => ({ plate, ...buildPlate(plate) }));

  if (options.check) {
    let ok = true;
    for (const { plate, svgBuffer, pngBuffer } of built) {
      const targets = [
        { file: path.join(outDir, `${plate.name}.svg`), expected: svgBuffer, label: 'SVG' },
        { file: path.join(outDir, `${plate.name}.png`), expected: pngBuffer, label: 'PNG' },
      ];
      for (const { file, expected, label } of targets) {
        const shown = displayPath(file);
        if (!existsSync(file)) {
          console.error(`MISSING ${label} ${shown}`);
          ok = false;
          continue;
        }
        const actual = readFileSync(file);
        if (!actual.equals(expected)) {
          console.error(
            `DRIFT ${label} ${shown}: committed ${actual.length} bytes, rebuilt ${expected.length} bytes`,
          );
          ok = false;
        } else {
          console.log(`OK ${label} ${shown} (${actual.length} bytes)`);
        }
      }
    }
    if (!ok) {
      console.error('Chart assets are out of date. Run: pnpm run build');
      process.exit(1);
    }
    return;
  }

  mkdirSync(outDir, { recursive: true });
  for (const { plate, svgBuffer, pngBuffer, pngSize } of built) {
    const svgPath = path.join(outDir, `${plate.name}.svg`);
    const pngPath = path.join(outDir, `${plate.name}.png`);
    writeFileSync(svgPath, svgBuffer);
    writeFileSync(pngPath, pngBuffer);
    console.log(`Wrote ${displayPath(svgPath)} (${svgBuffer.length} bytes)`);
    console.log(
      `Wrote ${displayPath(pngPath)} (${pngBuffer.length} bytes, ${pngSize.width}x${pngSize.height})`,
    );
  }
}

main();
