# DWG sidecar: Windows cross-build quality

## Toolchain

| Component | Version / path |
|---|---|
| Host | Linux x86_64 |
| Rust | stable 1.97.1 under `.rustup/`, target `x86_64-pc-windows-gnu` |
| Cargo | `.cargo-home/`, `Cargo.lock` enforced with `--locked` |
| Linker/dlltool | Zig 0.15.2 (`.toolchains/zig-x86_64-linux-0.15.2`) |
| MinGW import libs | w64devkit 2.12 / GCC 16.2 (`.toolchains/w64devkit`) |
| Build wrapper | `tools/dwg_extract/build-windows.sh` |

## Release profile

```toml
[profile.release]
opt-level = 3
lto = "thin"
codegen-units = 1
strip = "symbols"
```

Panic strategy remains `unwind`: DWG parsing should fail closed but retain
normal Rust error propagation. `target-cpu` is left at the portable
x86-64 baseline.

## Linker/PE properties

- PE32+ x86-64 console, subsystem version 6.0;
- `HIGH_ENTROPY_VA`, `DYNAMIC_BASE`, `NX_COMPAT` present;
- `--gc-sections`, `--nxcompat`, `--dynamicbase`;
- no `.debug_*`/symbol table in the shipped binary;
- dynamic CRT `msvcrt.dll` (supported on Windows 10+);
- no code-signing certificate in this workspace.

## Size

| Build | Size |
|---|---:|
| default release profile | 32 839 168 bytes |
| thin LTO + CGU=1 + strip symbols | 8 255 488 bytes |

## Verification performed

- `file`: PE32+ executable for MS Windows, x86-64;
- `objdump -p`: imports and ASLR/NX flags inspected;
- optimized Linux build of the same source: `tests/dwg` — 10 passed;
- Windows executable was **not executed** here (no Windows/Wine runtime);
  `target_prepare_windows.ps1` performs the sidecar smoke on target.

## Reproduce

```bash
./tools/dwg_extract/build-windows.sh
sha256sum tools/dwg_extract/bin/dds-dwg-extract.exe
```

Do not remove `.rustup/`, `.cargo-home/`, `.cargo-target/`,
`.toolchains/`, `.zig-cache/` or `~/.cache/ms-playwright`.
