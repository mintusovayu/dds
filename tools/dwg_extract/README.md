# dds-dwg-extract

Stable JSON sidecar for DDS DWG extraction.

```bash
cargo build --release
./target/release/dds-dwg-extract --input drawing.dwg --output document.json
```

Contract version is `format_version=1`, extractor version `1`.
The source DWG is read-only.
