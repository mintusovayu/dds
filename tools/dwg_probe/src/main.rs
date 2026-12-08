use acadrust::objects::ObjectType;
use acadrust::{DwgReader, EntityType};
use regex::Regex;
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::fs;
use std::path::Path;
use std::time::Instant;

#[derive(Serialize)]
struct ExtractedEntity {
    handle: String,
    kind: String,
    layer: String,
    text: String,
}

#[derive(Serialize)]
struct Counts {
    entities: usize,
    text: usize,
    mtext: usize,
    attributes: usize,
    dimensions: usize,
    tables: usize,
    inserts: usize,
    geometry: usize,
    unknown: usize,
}

#[derive(Serialize)]
struct LayoutProbe {
    name: String,
    paper_width_mm: f64,
    paper_height_mm: f64,
    paper_size: String,
    plot_rotation: i16,
    plot_paper_units: i16,
    plot_scale_numerator: f64,
    plot_scale_denominator: f64,
    plot_scale_type: i16,
    plot_scale_factor: f64,
}

#[derive(Serialize)]
struct Output {
    format: u32,
    file: String,
    sha256: String,
    size_bytes: u64,
    version: String,
    entities: Vec<ExtractedEntity>,
    counts: Counts,
    layouts: Vec<LayoutProbe>,
    parse_ms: u128,
}

fn strip_mtext(value: &str) -> String {
    let mut result = value.replace("\\P", "\n").replace("\\~", " ");
    let format = Regex::new(r"\\[A-Za-z][^;]*;").expect("regex");
    result = format.replace_all(&result, "").to_string();
    let groups = Regex::new(r"\\[Ww][^;]*;").expect("regex");
    result = groups.replace_all(&result, "").to_string();
    result = result.replace(['{', '}'], "");
    result.trim().to_string()
}

#[cfg(test)]
mod tests {
    use super::strip_mtext;

    #[test]
    fn strips_mtext_formatting_and_paragraphs() {
        let value = "{\\fGOST type A|b1|i0|c0|p34|;Текст\\PВторая строка}";
        let result = strip_mtext(value);
        assert!(result.contains("Текст"));
        assert!(result.contains("Вторая строка"));
        assert!(!result.contains("\\f"));
        assert!(!result.contains("\\P"));
        assert!(!result.contains('{'));
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args().nth(1).ok_or("usage: dds-dwg-probe file.dwg")?;
    let bytes = fs::read(&path)?;
    let digest = Sha256::digest(&bytes);
    let version = String::from_utf8_lossy(&bytes[..bytes.len().min(6)]).to_string();
    let started = Instant::now();
    let mut reader = DwgReader::from_file(Path::new(&path))?;
    let doc = reader.read()?;
    let mut counts = Counts { entities: 0, text: 0, mtext: 0, attributes: 0, dimensions: 0, tables: 0, inserts: 0, geometry: 0, unknown: 0 };
    let mut entities = Vec::new();
    let mut layouts = Vec::new();
    for object in doc.objects.values() {
        if let ObjectType::Layout(layout) = object {
            layouts.push(LayoutProbe {
                name: layout.name.clone(),
                paper_width_mm: layout.paper_width,
                paper_height_mm: layout.paper_height,
                paper_size: layout.paper_size.clone(),
                plot_rotation: layout.plot_rotation,
                plot_paper_units: layout.plot_paper_units,
                plot_scale_numerator: layout.plot_scale_numerator,
                plot_scale_denominator: layout.plot_scale_denominator,
                plot_scale_type: layout.plot_scale_type,
                plot_scale_factor: layout.plot_scale_factor,
            });
        }
    }
    for entity in doc.entities() {
        counts.entities += 1;
        let common = entity.common();
        let kind = entity.as_entity().entity_type().to_string();
        let mut text = String::new();
        match entity {
            EntityType::Text(t) => { counts.text += 1; text = t.value.clone(); }
            EntityType::MText(m) => { counts.mtext += 1; text = strip_mtext(&m.value); }
            EntityType::AttributeEntity(a) => { counts.attributes += 1; text = format!("{}={}", a.tag, a.value); }
            EntityType::AttributeDefinition(a) => { counts.attributes += 1; text = a.tag.clone(); }
            EntityType::Dimension(_) => { counts.dimensions += 1; }
            EntityType::Table(_) => { counts.tables += 1; }
            EntityType::Insert(_) => { counts.inserts += 1; }
            EntityType::Unknown(_) => { counts.unknown += 1; }
            _ => { counts.geometry += 1; }
        }
        entities.push(ExtractedEntity {
            handle: format!("{:?}", common.handle),
            kind,
            layer: common.layer.clone(),
            text,
        });
    }
    let out = Output {
        format: 1,
        file: path,
        sha256: format!("{:x}", digest),
        size_bytes: bytes.len() as u64,
        version: version.trim_end_matches('\0').to_string(),
        entities,
        counts,
        layouts,
        parse_ms: started.elapsed().as_millis(),
    };
    println!("{}", serde_json::to_string(&out)?);
    Ok(())
}
