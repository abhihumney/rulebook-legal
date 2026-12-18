# Local web fonts

These Latin-subset WOFF2 files are tracked in the repository so the Next.js
build and the Docker web build never fetch fonts over the network. They are
loaded in `web/src/app/layout.tsx` with `next/font/local` and exposed through
the existing `--font-sans` (Inter) and `--font-serif` (Newsreader) CSS
variables with `display: "swap"`.

## Provenance

All files were downloaded or generated on 2026-12-18 from the upstream
Google Fonts distributions:

| File                         | Family     | Source version | Weight axis | Bytes | SHA-256                                                            |
| :--------------------------- | :--------- | :------------- | :---------- | ----: | :----------------------------------------------------------------- |
| `Inter-latin-variable.woff2` | Inter      | 4.001 (v21)    | 100 900     | 48260 | `b7d69bafd0704aab5f420a560e89d7d1d9794670d298c0f9c643313cc15fbe38` |
| `Newsreader-latin-400.woff2` | Newsreader | 1.003 (v26)    | 400         | 22624 | `b939c8c01e6f4d05997bac7a540170162b0e72aa367b2727eeb983df1d8a7eea` |
| `Newsreader-latin-500.woff2` | Newsreader | 1.003 (v26)    | 500         | 23932 | `294c6bb22370479e5d319c225d8b1a8fd2bc687b15bdf3db7462ecbcd7649239` |
| `Newsreader-latin-600.woff2` | Newsreader | 1.003 (v26)    | 600         | 24108 | `a047d250758107b1298f5da437c7ab8fea5a72c6fcd59eb57ffad056db4feebc` |

Inter is the upstream Latin variable WOFF2 (weights 100 to 900). Newsreader
is the upstream Latin variable WOFF2 (weights 200 to 800) statically
instanced at weights 400, 500, and 600 with `fontTools` 4.60.2
(`instantiateVariableFont(..., {"wght": weight}, updateFontNames=True)`),
matching the three weights the layout requested before local fonts. Both
families cover Latin only; a future localization effort with non-Latin
scripts needs wider subset assets (see `docs/internationalization.md`).

Upstream projects:

- Inter: https://github.com/rsms/inter
- Newsreader: https://github.com/productiontype/Newsreader

## License

Both families are licensed under the SIL Open Font License, Version 1.1. The
full license texts are tracked beside the fonts as `OFL-Inter.txt` and
`OFL-Newsreader.txt`. Keep both files with the font binaries when updating or
redistributing them.
