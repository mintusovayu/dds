# DDS DWG probe (research)

Minimal `acadrust` 0.6.9 reader used for the CadCraft/DWG feasibility
study. It does not modify the DWG and does not use the CadCraft UI.

```bash
cd tools/dwg_probe
CARGO_HOME=$PWD/../../.dwg-research/cargo \
CARGO_TARGET_DIR=$PWD/../../.dwg-research/target \
cargo run --release -- path/to/file.dwg
```

Output: entity totals for TEXT, MTEXT, attributes, dimensions, tables,
block inserts, plus up to 20 text samples.
