# DWG scene schema

`dwg_scene.schema.json` is generated from Rust serde types:

```bash
.dwg-research/target/release/dds-dwg-extract --schema > schemas/dwg_scene.schema.json
```

Check freshness:

```bash
python tools/check_scene_schema.py
```

Source of truth: `tools/dwg_extract/src/scene.rs` (`JsonSchema` derives).
