# dds-dwg-extract

Stable JSON sidecar for DDS DWG extraction.

```bash
cargo build --release
./target/release/dds-dwg-extract --input drawing.dwg --output document.json
```

Contract version is `format_version=1`, extractor version `1`.
The source DWG is read-only.

## Windows cross-build on this workstation

The Windows target is built **on this Linux workstation**, not on the
target. The toolchain is kept under `.toolchains/`:

- `.rustup` — Rust toolchain + `x86_64-pc-windows-gnu` std;
- `.cargo-home` — fetched crates (including `acadrust`);
- `.toolchains/zig-x86_64-linux-0.15.2` — Zig compiler/linker/dlltool;
- `.toolchains/w64devkit` — mingw import libraries;
- `.toolchains/bin` — `x86_64-w64-mingw32-*` wrappers.

Build and install the binary:

```bash
./tools/dwg_extract/build-windows.sh
```

The resulting `tools/dwg_extract/bin/dds-dwg-extract.exe` must be copied
into the release zip. Do **not** remove `.toolchains`, `.rustup`,
`.cargo-home`, `.cargo-target`, `.zig-cache`, or the Playwright cache.
