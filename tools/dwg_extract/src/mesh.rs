//! Shaded 3D mesh export for the optional WebGL viewer.
//!
//! This uses acadrust's public `render` compiler (wgpu feature) only for CPU
//! tessellation; no GPU/device is created here.

use serde_json::{json, Value};
use sha2::{Digest, Sha256};

use acadrust::render::{compile, CompileOptions, DisplaySpace, SolidStyle};
use acadrust::types::Vector3;
use acadrust::DwgReader;

fn point(value: Vector3) -> [f64; 3] {
    [value.x, value.y, value.z]
}

fn normal(a: Vector3, b: Vector3, c: Vector3) -> Vector3 {
    let value = (b - a).cross(&(c - a));
    if value.length_squared() > 1e-24 {
        value.normalize()
    } else {
        Vector3::UNIT_Z
    }
}

fn colour(rgb: [u8; 3]) -> String {
    format!("#{:02x}{:02x}{:02x}", rgb[0], rgb[1], rgb[2])
}

pub fn extract_mesh_file(path: &str, max_triangles: usize) -> Result<Value, String> {
    let bytes = std::fs::read(path).map_err(|error| error.to_string())?;
    let sha = format!("{:x}", Sha256::digest(&bytes));
    let version = String::from_utf8_lossy(&bytes[..bytes.len().min(6)])
        .trim_end_matches('\0')
        .to_string();
    let mut reader =
        DwgReader::from_file(std::path::Path::new(path)).map_err(|error| error.to_string())?;
    let document = reader.read().map_err(|error| error.to_string())?;

    let options = CompileOptions {
        space: DisplaySpace::Model,
        solid_style: SolidStyle::ShadedWithEdges,
        chord_tolerance: Some(0.05),
        ..Default::default()
    };
    let display = compile(&document, &options);
    let mut triangles = Vec::<Value>::new();
    let mut used = 0usize;
    for fill in &display.fills {
        if fill.background {
            continue;
        }
        let rgb = colour(fill.style.rgb);
        for (index, chunk) in fill.triangles.chunks_exact(3).enumerate() {
            if used >= max_triangles {
                break;
            }
            let face_normal = fill
                .normals
                .get(index * 3)
                .copied()
                .unwrap_or_else(|| normal(chunk[0], chunk[1], chunk[2]));
            triangles.push(json!({
                "p": [point(chunk[0]), point(chunk[1]), point(chunk[2])],
                "n": [point(face_normal), point(face_normal), point(face_normal)],
                "c": rgb,
            }));
            used += 1;
        }
        if used >= max_triangles {
            break;
        }
    }
    let bounds = display
        .bounds_min_max()
        .map(|(min, max)| json!({"min": point(min), "max": point(max)}));
    Ok(json!({
        "mesh_version": 1,
        "file_sha256": sha,
        "acad_version": version,
        "bounds": bounds,
        "triangles": triangles,
        "stats": {
            "triangles": used,
            "fills": display.fills.len(),
            "strokes": display.strokes.len(),
            "truncated": used >= max_triangles,
        },
    }))
}
