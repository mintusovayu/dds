use std::collections::{BTreeMap, HashSet};
use std::process::ExitCode;

fn usage() -> String {
    "usage: dds-dwg-extract --input FILE [--output FILE] [--max-entities N] [--max-file-bytes N] [--scene|--audit|--mesh|--meta]\n       dds-dwg-extract --schema\n"
        .to_string()
}

fn parse_args() -> Result<
    (
        String,
        Option<String>,
        usize,
        u64,
        bool,
        bool,
        bool,
        usize,
        Option<String>,
        bool,
    ),
    String,
> {
    let mut args = std::env::args().skip(1);
    let mut input = None;
    let mut output = None;
    let mut max_entities = 2_000_000usize;
    let mut max_file_bytes = 0u64;
    let mut scene = false;
    let mut audit = false;
    let mut mesh = false;
    let mut meta = false;
    let mut max_triangles = 1_000_000usize;
    let mut layout: Option<String> = None;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--input" => input = args.next(),
            "--output" => output = args.next(),
            "--max-entities" => {
                max_entities = args
                    .next()
                    .ok_or("missing --max-entities value")?
                    .parse()
                    .map_err(|_| "invalid --max-entities")?;
            }
            "--max-file-bytes" => {
                max_file_bytes = args
                    .next()
                    .ok_or("missing --max-file-bytes value")?
                    .parse()
                    .map_err(|_| "invalid --max-file-bytes")?;
            }
            "--scene" => scene = true,
            "--audit" => audit = true,
            "--mesh" => mesh = true,
            "--meta" => meta = true,
            "--layout" => {
                layout = Some(args.next().ok_or("missing --layout value")?.to_string());
            }
            "--max-triangles" => {
                max_triangles = args
                    .next()
                    .ok_or("missing --max-triangles value")?
                    .parse()
                    .map_err(|_| "invalid --max-triangles")?;
            }
            "-h" | "--help" => return Err(usage()),
            other => return Err(format!("unknown argument: {other}\n{}", usage())),
        }
    }
    Ok((
        input.ok_or("missing --input")?,
        output,
        max_entities,
        max_file_bytes,
        scene,
        audit,
        mesh,
        max_triangles,
        layout,
        meta,
    ))
}

fn valid_bbox(bbox: Option<&[f64]>) -> bool {
    match bbox {
        Some(values) if values.len() == 6 => {
            values.iter().all(|v| v.is_finite()) && values[0] <= values[3] && values[1] <= values[4]
        }
        Some(_) => false,
        None => true,
    }
}

fn audit_payload(scene: &dds_dwg_extract::scene::SceneArtifact) -> serde_json::Value {
    let mut layout_stats: BTreeMap<&str, (usize, usize, usize)> = BTreeMap::new();
    for layout in &scene.layouts {
        layout_stats.insert(layout.name.as_str(), (0, 0, 0));
    }
    let mut kinds: BTreeMap<&str, usize> = BTreeMap::new();
    let mut spaces: BTreeMap<&str, usize> = BTreeMap::new();
    let mut unsupported_kinds: BTreeMap<&str, usize> = BTreeMap::new();
    let mut layer_stats: BTreeMap<&str, (usize, usize, usize)> = BTreeMap::new();
    let mut handles: HashSet<&str> = HashSet::new();
    let mut duplicates = 0usize;
    let mut invalid_bbox = 0usize;
    let mut empty_bbox = 0usize;
    let mut text_chars = 0usize;
    let mut text_entities = 0usize;
    let mut nonempty_text = 0usize;
    let mut max_block_depth = 0usize;
    let mut paper_entities = 0usize;
    let mut clip_entities = 0usize;
    let mut fill_entities = 0usize;
    let mut font_entities = 0usize;
    let mut viewport_entities = 0usize;
    let mut line_type_entities = 0usize;
    for entity in &scene.entities {
        let entry = layout_stats.entry(entity.layout.as_str()).or_default();
        entry.0 += 1;
        if entity.space == "paper" {
            paper_entities += 1;
        }
        *spaces.entry(entity.space.as_str()).or_default() += 1;
        *kinds.entry(entity.kind.as_str()).or_default() += 1;
        let layer = layer_stats.entry(entity.layer.as_str()).or_default();
        layer.0 += 1;
        if entity.geometry.kind == "unsupported" {
            entry.1 += 1;
            layer.1 += 1;
            *unsupported_kinds.entry(entity.kind.as_str()).or_default() += 1;
        }
        if !valid_bbox(entity.bbox.as_deref()) {
            entry.2 += 1;
            layer.2 += 1;
            invalid_bbox += 1;
        }
        if entity.bbox.is_none() {
            empty_bbox += 1;
        }
        if !handles.insert(entity.handle.as_str()) {
            duplicates += 1;
        }
        max_block_depth = max_block_depth.max(entity.block_path.len());
        if entity.clip.is_some() {
            clip_entities += 1;
        }
        if entity.fill_pattern.is_some()
            || entity.fill_gradient.is_some()
            || entity.fill_loops.is_some()
            || entity.hatch_loops.is_some()
        {
            fill_entities += 1;
        }
        if entity.font.is_some() {
            font_entities += 1;
        }
        if entity.kind == "VIEWPORT" {
            viewport_entities += 1;
        }
        if entity.line_type.is_some() {
            line_type_entities += 1;
        }
        if let Some(text) = entity.geometry.text.as_deref() {
            let chars = text.chars().count();
            text_chars += chars;
            text_entities += 1;
            if chars > 0 {
                nonempty_text += 1;
            }
        }
    }
    let layouts: Vec<serde_json::Value> = scene
        .layouts
        .iter()
        .map(|layout| {
            let (entities, unsupported, bad) = layout_stats
                .get(layout.name.as_str())
                .copied()
                .unwrap_or((0, 0, 0));
            serde_json::json!({
                "name": layout.name,
                "kind": layout.kind,
                "entities": entities,
                "unsupported": unsupported,
                "invalid_bbox": bad,
            })
        })
        .collect();
    let layers: Vec<serde_json::Value> = scene
        .layers
        .iter()
        .map(|layer| {
            let (entities, unsupported, bad) = layer_stats
                .get(layer.name.as_str())
                .copied()
                .unwrap_or((0, 0, 0));
            serde_json::json!({
                "name": layer.name,
                "visible": layer.visible,
                "plottable": layer.plottable,
                "declared_entities": layer.entity_count,
                "entities": entities,
                "unsupported": unsupported,
                "invalid_bbox": bad,
            })
        })
        .collect();
    let extents_valid = match scene.extents.as_deref() {
        Some(values) => {
            values.len() == 6
                && values.iter().all(|v| v.is_finite())
                && values[0] <= values[3]
                && values[1] <= values[4]
        }
        None => false,
    };
    serde_json::json!({
        "audit_version": 1,
        "scene_format_version": scene.scene_format_version,
        "extractor_version": scene.extractor_version,
        "file_sha256": scene.file_sha256,
        "acad_version": scene.acad_version,
        "entities": scene.entities.len(),
        "layouts": layouts,
        "layers": layers,
        "spaces": spaces,
        "kinds": kinds,
        "unsupported": unsupported_kinds.values().sum::<usize>(),
        "unsupported_kinds": unsupported_kinds,
        "invalid_bbox": invalid_bbox,
        "empty_bbox": empty_bbox,
        "duplicate_handles": duplicates,
        "unique_handles": handles.len(),
        "text_entities": text_entities,
        "nonempty_text": nonempty_text,
        "text_chars": text_chars,
        "max_block_depth": max_block_depth,
        "paper_entities": paper_entities,
        "clip_entities": clip_entities,
        "fill_entities": fill_entities,
        "font_entities": font_entities,
        "viewport_entities": viewport_entities,
        "line_type_entities": line_type_entities,
        "extents": scene.extents,
        "extents_valid": extents_valid,
        "paper_unit_mm": scene.paper_unit_mm,
        "plot_dpi": scene.plot_dpi,
        "stats": scene.stats.clone(),
    })
}
fn main() -> ExitCode {
    if std::env::args().skip(1).any(|arg| arg == "--schema") {
        println!("{}", dds_dwg_extract::scene::scene_schema());
        return ExitCode::SUCCESS;
    }
    let (
        input,
        output,
        max_entities,
        max_file_bytes,
        scene_mode,
        audit_mode,
        mesh_mode,
        max_triangles,
        layout,
        meta_mode,
    ) = match parse_args() {
        Ok(values) => values,
        Err(message) => {
            eprintln!("{message}");
            return ExitCode::from(2);
        }
    };
    if [scene_mode, audit_mode, mesh_mode, meta_mode]
        .into_iter()
        .filter(|value| *value)
        .count()
        > 1
    {
        eprintln!("--scene, --audit, --mesh and --meta are mutually exclusive");
        return ExitCode::from(2);
    }
    if max_file_bytes > 0 {
        match std::fs::metadata(&input) {
            Ok(metadata) if metadata.len() > max_file_bytes => {
                eprintln!("input exceeds max_file_bytes={max_file_bytes}");
                return ExitCode::from(64);
            }
            Ok(_) => {}
            Err(error) => {
                eprintln!("cannot stat input: {error}");
                return ExitCode::from(66);
            }
        }
    }
    if let Some(ref output_path) = output {
        if std::fs::canonicalize(&input).ok() == std::fs::canonicalize(output_path).ok() {
            eprintln!("refusing to overwrite the source DWG");
            return ExitCode::from(2);
        }
    }
    if mesh_mode {
        return match dds_dwg_extract::mesh::extract_mesh_file(&input, max_triangles) {
            Ok(payload) => {
                let json = serde_json::to_string(&payload).unwrap_or_default();
                if let Some(path) = output {
                    if std::fs::write(path, json).is_err() {
                        return ExitCode::from(3);
                    }
                } else {
                    println!("{json}");
                }
                ExitCode::SUCCESS
            }
            Err(err) => {
                eprintln!("mesh failed: {err}");
                ExitCode::from(1)
            }
        };
    }
    if meta_mode {
        // Metadata only needs layouts/layers; cap entity collection so huge
        // drawings do not pay for a full scene just to read the header.
        let meta_entities = max_entities.min(50_000);
        return match dds_dwg_extract::scene::extract_scene_file(&input, meta_entities) {
            Ok(scene) => {
                let mut layout_extents = serde_json::Map::new();
                for layout in &scene.layouts {
                    let mut min_x = f64::INFINITY;
                    let mut min_y = f64::INFINITY;
                    let mut max_x = f64::NEG_INFINITY;
                    let mut max_y = f64::NEG_INFINITY;
                    for entity in &scene.entities {
                        if entity.layout != layout.name {
                            continue;
                        }
                        let Some(bbox) = &entity.bbox else { continue };
                        if bbox.len() != 6 {
                            continue;
                        }
                        min_x = min_x.min(bbox[0]);
                        min_y = min_y.min(bbox[1]);
                        max_x = max_x.max(bbox[3]);
                        max_y = max_y.max(bbox[4]);
                    }
                    let value = if min_x.is_finite() && max_x >= min_x {
                        serde_json::json!([min_x, min_y, 0.0, max_x, max_y, 0.0])
                    } else {
                        serde_json::Value::Null
                    };
                    layout_extents.insert(layout.name.clone(), value);
                }
                let payload = serde_json::json!({
                    "meta_version": 1,
                    "file_sha256": scene.file_sha256,
                    "acad_version": scene.acad_version,
                    "layouts": scene.layouts,
                    "layers": scene.layers,
                    "extents": scene.extents,
                    "layout_extents": layout_extents,
                    "paper_unit_mm": scene.paper_unit_mm,
                    "drawing_units": scene.drawing_units,
                    "plot_dpi": scene.plot_dpi,
                    "stats": scene.stats,
                });
                let json = serde_json::to_string(&payload).unwrap_or_default();
                if let Some(path) = output {
                    if std::fs::write(path, json).is_err() {
                        return ExitCode::from(3);
                    }
                } else {
                    println!("{json}");
                }
                ExitCode::SUCCESS
            }
            Err(err) => {
                eprintln!("meta failed: {err}");
                ExitCode::from(1)
            }
        };
    }
    if audit_mode {
        return match dds_dwg_extract::scene::extract_scene_file(&input, max_entities) {
            Ok(scene) => {
                let json = serde_json::to_string(&audit_payload(&scene)).unwrap_or_default();
                if let Some(path) = output {
                    if std::fs::write(path, json).is_err() {
                        return ExitCode::from(3);
                    }
                } else {
                    println!("{json}");
                }
                ExitCode::SUCCESS
            }
            Err(err) => {
                eprintln!("audit failed: {err}");
                ExitCode::from(1)
            }
        };
    }
    if scene_mode {
        return match dds_dwg_extract::scene::extract_scene_file_layout(
            &input,
            max_entities,
            layout.as_deref(),
        ) {
            Ok(scene) => match serde_json::to_string(&scene) {
                Ok(json) => {
                    if let Some(path) = output {
                        if std::fs::write(path, json).is_err() {
                            return ExitCode::from(3);
                        }
                    } else {
                        println!("{json}");
                    }
                    ExitCode::SUCCESS
                }
                Err(_) => ExitCode::from(3),
            },
            Err(err) => {
                eprintln!("scene failed: {err}");
                ExitCode::from(1)
            }
        };
    }
    match dds_dwg_extract::extract_file(&input, max_entities, max_file_bytes) {
        Ok(artifact) => match serde_json::to_string(&artifact) {
            Ok(json) => {
                if let Some(path) = output {
                    if let Err(err) = std::fs::write(&path, json) {
                        eprintln!("write failed: {err}");
                        return ExitCode::from(3);
                    }
                } else {
                    println!("{json}");
                }
                ExitCode::SUCCESS
            }
            Err(err) => {
                eprintln!("serialize failed: {err}");
                ExitCode::from(3)
            }
        },
        Err(err) => {
            eprintln!("extract failed: {err}");
            ExitCode::from(1)
        }
    }
}
