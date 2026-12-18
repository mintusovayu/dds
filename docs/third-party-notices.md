# Third-party notices

## PDF.js 6.5.438

The PDF viewport uses Mozilla PDF.js, vendored under
`dds_web/static/js/vendor/pdfjs/6.5.438/`.

- License: Apache License 2.0 (`pdfjs/6.5.438/LICENSE`).
- Included subcomponent notices:
  - `cmaps/LICENSE`;
  - `standard_fonts/LICENSE_FOXIT`, `standard_fonts/LICENSE_LIBERATION`;
  - `wasm/LICENSE_*`.
- PDF.js is not loaded from a CDN; the worker, CMaps, standard fonts and wasm
  assets are shipped with DDS.

## License files shipped

The vendored PDF.js directory contains the complete PDF.js license plus
component licenses for CMaps, standard fonts and wasm codecs.
