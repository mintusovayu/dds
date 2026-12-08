#![allow(
    clippy::too_many_arguments,
    clippy::type_complexity,
    clippy::format_in_format_args
)]

//! Stable JSON extraction contract for DDS DWG artifacts.
//!
//! Phase B adds effective text traversal: block definitions are templates,
//! INSERT occurrences are expanded, attributes/table cells/dimensions become
//! text units with provenance. The source DWG is never written.

use acadrust::objects::ObjectType;
use acadrust::{DwgReader, EntityType};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;
use std::time::Instant;

pub mod mesh;
pub mod scene;

pub const EXTRACTOR_VERSION: u32 = 4;
pub const FORMAT_VERSION: u32 = 2;
const MAX_BLOCK_DEPTH: usize = 32;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct FileInfo {
    pub path: String,
    pub name: String,
    pub sha256: String,
    pub size_bytes: u64,
    pub acad_version: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct LayerInfo {
    pub name: String,
    pub entity_count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct LayoutInfo {
    pub name: String,
    pub kind: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct EntityInfo {
    pub handle: String,
    pub kind: String,
    pub layer: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct TextUnit {
    pub handle: String,
    pub source_type: String,
    pub layer: String,
    pub raw_text: String,
    pub clean_text: String,
    pub space: String,
    pub layout: String,
    pub block_path: Vec<String>,
    pub parent_handle: Option<String>,
    pub bbox: Option<Vec<f64>>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct Stats {
    pub entities: usize,
    pub text: usize,
    pub mtext: usize,
    pub attributes: usize,
    pub dimensions: usize,
    pub tables: usize,
    pub inserts: usize,
    pub geometry: usize,
    pub unknown: usize,
    pub nonempty_text: usize,
    pub text_chars: usize,
    pub effective_text_units: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Diagnostic {
    pub code: String,
    pub severity: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Artifact {
    pub format_version: u32,
    pub extractor_version: u32,
    pub status: String,
    pub file: FileInfo,
    pub layers: Vec<LayerInfo>,
    pub layouts: Vec<LayoutInfo>,
    pub entities: Vec<EntityInfo>,
    pub text_units: Vec<TextUnit>,
    pub diagnostics: Vec<Diagnostic>,
    pub stats: Stats,
    pub parse_ms: u128,
}

/// Normalize MTEXT control sequences into a searchable/display-safe string.
pub fn normalize_mtext(value: &str) -> String {
    let mut result = String::with_capacity(value.len());
    let chars: Vec<char> = value.chars().collect();
    let mut index = 0;
    while index < chars.len() {
        let current = chars[index];
        if current == '\\' && index + 1 < chars.len() {
            let next = chars[index + 1];
            match next {
                'P' => {
                    result.push('\n');
                    index += 2;
                    continue;
                }
                '~' => {
                    result.push(' ');
                    index += 2;
                    continue;
                }
                '\\' | '{' | '}' => {
                    result.push(next);
                    index += 2;
                    continue;
                }
                _ if next.is_ascii_alphabetic() => {
                    let mut end = index + 2;
                    while end < chars.len() && chars[end] != ';' {
                        end += 1;
                    }
                    index = if end < chars.len() {
                        end + 1
                    } else {
                        chars.len()
                    };
                    continue;
                }
                _ => {
                    result.push(next);
                    index += 2;
                    continue;
                }
            }
        }
        if current != '{' && current != '}' {
            result.push(current);
        }
        index += 1;
    }
    result.trim().to_string()
}

pub fn detect_version(bytes: &[u8]) -> String {
    String::from_utf8_lossy(&bytes[..bytes.len().min(6)])
        .trim_end_matches('\0')
        .to_string()
}

fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn handle_of(common: &acadrust::entities::EntityCommon) -> String {
    format!("{:?}", common.handle)
}

fn effective_handle(
    common: &acadrust::entities::EntityCommon,
    parent_handle: Option<&String>,
    fallback: &str,
) -> String {
    if common.handle.value() == 0 {
        parent_handle
            .cloned()
            .unwrap_or_else(|| format!("anon:{fallback}"))
    } else {
        handle_of(common)
    }
}

fn bbox_of(entity: &EntityType) -> Option<Vec<f64>> {
    let bbox = entity.as_entity().bounding_box();
    let values = [
        bbox.min.x, bbox.min.y, bbox.min.z, bbox.max.x, bbox.max.y, bbox.max.z,
    ];
    if values.iter().all(|value| value.is_finite()) {
        Some(values.to_vec())
    } else {
        None
    }
}

fn layout_name(
    block_name: &str,
    record_handle: u64,
    layout_by_block: &BTreeMap<u64, String>,
) -> String {
    if block_name == "*Model_Space" {
        return "Model".to_string();
    }
    layout_by_block
        .get(&record_handle)
        .cloned()
        .unwrap_or_else(|| block_name.trim_start_matches('*').to_string())
}

fn layout_kind(block_name: &str) -> &'static str {
    if block_name == "*Model_Space" {
        "model"
    } else {
        "paper"
    }
}

fn layout_names_by_block(doc: &acadrust::CadDocument) -> BTreeMap<u64, String> {
    let mut result = BTreeMap::new();
    for object in doc.objects.values() {
        if let ObjectType::Layout(layout) = object {
            result.insert(layout.block_record.value(), layout.name.clone());
        }
    }
    result
}

fn push_text(
    out: &mut Vec<TextUnit>,
    stats: &mut Stats,
    handle: String,
    source_type: &str,
    layer: String,
    raw_text: String,
    clean_text: String,
    space: &str,
    layout: &str,
    block_path: &[String],
    parent_handle: Option<String>,
    bbox: Option<Vec<f64>>,
) {
    let clean = clean_text.trim().to_string();
    if clean.is_empty() {
        return;
    }
    stats.effective_text_units += 1;
    stats.nonempty_text += 1;
    stats.text_chars += clean.chars().count();
    out.push(TextUnit {
        handle,
        source_type: source_type.to_string(),
        layer,
        raw_text,
        clean_text: clean,
        space: space.to_string(),
        layout: layout.to_string(),
        block_path: block_path.to_vec(),
        parent_handle,
        bbox,
    });
}

fn table_texts(
    table: &acadrust::entities::Table,
    parent_handle: &str,
    space: &str,
    layout: &str,
    block_path: &[String],
    out: &mut Vec<TextUnit>,
    stats: &mut Stats,
) {
    let table_handle = effective_handle(&table.common, Some(&parent_handle.to_string()), "table");
    let layer = table.common.layer.clone();
    let bbox = bbox_of(&EntityType::Table(Box::new(table.clone())));
    for (row_index, row) in table.rows.iter().enumerate() {
        for (col_index, cell) in row.cells.iter().enumerate() {
            for content in &cell.contents {
                let text = if !content.value.text.is_empty() {
                    content.value.text.clone()
                } else {
                    content.value.formatted_value.clone()
                };
                let clean = normalize_mtext(&text);
                push_text(
                    out,
                    stats,
                    format!("{table_handle}:{row_index}:{col_index}"),
                    "TABLE",
                    layer.clone(),
                    text,
                    clean,
                    space,
                    layout,
                    block_path,
                    Some(parent_handle.to_string()),
                    bbox.clone(),
                );
            }
        }
    }
}

fn dimension_text(dimension: &acadrust::entities::Dimension) -> String {
    let base = dimension.base();
    if let Some(text) = base.text_override() {
        if !text.trim().is_empty() {
            return text.replace("<>", &format!("{:.3}", dimension.measurement()));
        }
    }
    format!("{:.3}", dimension.measurement())
}

fn collect_entity(
    doc: &acadrust::CadDocument,
    entity: &EntityType,
    space: &str,
    layout: &str,
    block_path: &[String],
    parent_handle: Option<String>,
    depth: usize,
    diagnostics: &mut Vec<Diagnostic>,
    out: &mut Vec<TextUnit>,
    stats: &mut Stats,
) {
    if depth > MAX_BLOCK_DEPTH {
        diagnostics.push(Diagnostic {
            code: "block_depth".into(),
            severity: "warning".into(),
            message: format!("block nesting exceeded {MAX_BLOCK_DEPTH}"),
        });
        return;
    }
    let fallback = format!("{depth}:{}:{:?}", block_path.join(":"), bbox_of(entity));
    let entity_handle = effective_handle(entity.common(), parent_handle.as_ref(), &fallback);
    match entity {
        EntityType::Insert(insert) => {
            let insert_handle = effective_handle(
                &insert.common,
                parent_handle.as_ref(),
                &format!("insert:{depth}:{:?}", bbox_of(entity)),
            );
            let mut attribute_path = block_path.to_vec();
            attribute_path.push(insert.block_name.clone());
            for (index, attribute) in insert.attributes.iter().enumerate() {
                push_text(
                    out,
                    stats,
                    format!("{insert_handle}:attrib:{index}"),
                    "ATTRIB",
                    attribute.common.layer.clone(),
                    format!("{}={}", attribute.tag, attribute.value),
                    normalize_mtext(&attribute.value),
                    space,
                    layout,
                    &attribute_path,
                    Some(insert_handle.clone()),
                    bbox_of(&EntityType::AttributeEntity(attribute.clone())),
                );
            }
            let expanded = insert.explode_from_document(doc);
            if expanded.is_empty() {
                diagnostics.push(Diagnostic {
                    code: "insert_not_expanded".into(),
                    severity: "warning".into(),
                    message: format!(
                        "insert {insert_handle} of {} not expanded",
                        insert.block_name
                    ),
                });
            }
            for (index, child) in expanded.iter().enumerate() {
                let mut child_path = block_path.to_vec();
                child_path.push(insert.block_name.clone());
                collect_entity(
                    doc,
                    child,
                    space,
                    layout,
                    &child_path,
                    Some(format!("{insert_handle}:{index}")),
                    depth + 1,
                    diagnostics,
                    out,
                    stats,
                );
            }
        }
        EntityType::MultiLeader(leader) => {
            let parent = parent_handle
                .clone()
                .unwrap_or_else(|| format!("{:?}", leader.common.handle));
            for (index, child) in EntityType::MultiLeader(leader.clone())
                .explode()
                .iter()
                .enumerate()
            {
                collect_entity(
                    doc,
                    child,
                    space,
                    layout,
                    block_path,
                    Some(format!("{parent}:mleader:{index}")),
                    depth + 1,
                    diagnostics,
                    out,
                    stats,
                );
            }
        }
        EntityType::Text(text) => {
            push_text(
                out,
                stats,
                entity_handle,
                "TEXT",
                text.common.layer.clone(),
                text.value.clone(),
                text.value.clone(),
                space,
                layout,
                block_path,
                parent_handle,
                bbox_of(entity),
            );
        }
        EntityType::MText(text) => {
            push_text(
                out,
                stats,
                entity_handle,
                "MTEXT",
                text.common.layer.clone(),
                text.value.clone(),
                normalize_mtext(&text.value),
                space,
                layout,
                block_path,
                parent_handle,
                bbox_of(entity),
            );
        }
        EntityType::AttributeEntity(attribute) => {
            push_text(
                out,
                stats,
                entity_handle,
                "ATTRIB",
                attribute.common.layer.clone(),
                format!("{}={}", attribute.tag, attribute.value),
                normalize_mtext(&attribute.value),
                space,
                layout,
                block_path,
                parent_handle,
                bbox_of(entity),
            );
        }
        EntityType::AttributeDefinition(_) => {
            // ATTDEF is a block-definition template, not visible text.
            // The effective value lives in AttributeEntity (ATTRIB).
        }
        EntityType::Dimension(dimension) => {
            let text = dimension_text(dimension);
            push_text(
                out,
                stats,
                entity_handle,
                "DIMENSION",
                dimension.base().common.layer.clone(),
                text.clone(),
                text,
                space,
                layout,
                block_path,
                parent_handle,
                bbox_of(entity),
            );
        }
        EntityType::Table(table) => {
            let parent = parent_handle
                .clone()
                .unwrap_or_else(|| handle_of(&table.common));
            table_texts(table, &parent, space, layout, block_path, out, stats);
        }
        _ => {}
    }
}

fn collect_effective_text(
    doc: &acadrust::CadDocument,
    diagnostics: &mut Vec<Diagnostic>,
    stats: &mut Stats,
) -> Vec<TextUnit> {
    let mut out = Vec::new();
    let layout_by_block = layout_names_by_block(doc);
    for record in doc.block_records.iter() {
        let is_model = record.name == "*Model_Space";
        let is_paper = record.name.starts_with("*Paper_Space");
        if !is_model && !is_paper {
            continue;
        }
        let layout = layout_name(&record.name, record.handle.value(), &layout_by_block);
        let space = if is_model { "model" } else { "paper" };
        for entity in doc.entities_in_block(&record.name) {
            collect_entity(
                doc,
                entity,
                space,
                &layout,
                &[],
                None,
                0,
                diagnostics,
                &mut out,
                stats,
            );
        }
    }
    out
}

pub fn extract_bytes(path: &str, bytes: &[u8], max_entities: usize) -> Result<Artifact, String> {
    let started = Instant::now();
    let version = detect_version(bytes);
    let mut reader = DwgReader::from_file(Path::new(path)).map_err(|err| err.to_string())?;
    let doc = reader.read().map_err(|err| err.to_string())?;
    let mut stats = Stats::default();
    let mut entities = Vec::new();
    let mut layer_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut diagnostics = Vec::new();
    let mut partial = false;
    for entity in doc.entities() {
        if max_entities > 0 && stats.entities >= max_entities {
            partial = true;
            diagnostics.push(Diagnostic {
                code: "entity_limit".into(),
                severity: "warning".into(),
                message: format!("entity limit reached at {max_entities}"),
            });
            break;
        }
        stats.entities += 1;
        let common = entity.common();
        let kind = entity.as_entity().entity_type().to_string();
        *layer_counts.entry(common.layer.clone()).or_insert(0) += 1;
        entities.push(EntityInfo {
            handle: format!("{:?}", common.handle),
            kind: kind.clone(),
            layer: common.layer.clone(),
        });
        match entity {
            EntityType::Text(_) => stats.text += 1,
            EntityType::MText(_) => stats.mtext += 1,
            EntityType::AttributeEntity(_) | EntityType::AttributeDefinition(_) => {
                stats.attributes += 1
            }
            EntityType::Dimension(_) => stats.dimensions += 1,
            EntityType::Table(_) => stats.tables += 1,
            EntityType::Insert(_) => stats.inserts += 1,
            EntityType::Unknown(_) => stats.unknown += 1,
            _ => stats.geometry += 1,
        }
    }
    let layout_by_block = layout_names_by_block(&doc);
    let layouts = doc
        .block_records
        .iter()
        .filter(|record| record.name == "*Model_Space" || record.name.starts_with("*Paper_Space"))
        .map(|record| LayoutInfo {
            name: layout_name(&record.name, record.handle.value(), &layout_by_block),
            kind: layout_kind(&record.name).to_string(),
        })
        .collect::<Vec<_>>();
    let text_units = collect_effective_text(&doc, &mut diagnostics, &mut stats);
    let layers = layer_counts
        .into_iter()
        .map(|(name, entity_count)| LayerInfo { name, entity_count })
        .collect();
    Ok(Artifact {
        format_version: FORMAT_VERSION,
        extractor_version: EXTRACTOR_VERSION,
        status: if partial {
            "PARTIAL".into()
        } else {
            "OK".into()
        },
        file: FileInfo {
            path: path.to_string(),
            name: Path::new(path)
                .file_name()
                .map(|value| value.to_string_lossy().to_string())
                .unwrap_or_default(),
            sha256: sha256(bytes),
            size_bytes: bytes.len() as u64,
            acad_version: version,
        },
        layers,
        layouts,
        entities,
        text_units,
        diagnostics,
        stats,
        parse_ms: started.elapsed().as_millis(),
    })
}

pub fn extract_file(
    path: &str,
    max_entities: usize,
    max_file_bytes: u64,
) -> Result<Artifact, String> {
    let metadata = fs::metadata(path).map_err(|err| err.to_string())?;
    if max_file_bytes > 0 && metadata.len() > max_file_bytes {
        return Err(format!("file exceeds max_file_bytes={max_file_bytes}"));
    }
    let bytes = fs::read(path).map_err(|err| err.to_string())?;
    extract_bytes(path, &bytes, max_entities)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_mtext_controls() {
        let value = "{\\fGOST type A|b1;Текст\\PВторая строка\\W1; хвост}";
        assert_eq!(normalize_mtext(value), "Текст\nВторая строка хвост");
    }

    #[test]
    fn detects_dwg_version() {
        assert_eq!(detect_version(b"AC1032xxxx"), "AC1032");
        assert_eq!(detect_version(b"AC"), "AC");
    }

    #[test]
    fn rejects_missing_file() {
        assert!(extract_file("/definitely/missing.dwg", 10, 0).is_err());
    }

    #[test]
    fn enforces_file_size_limit_before_parse() {
        let path =
            std::env::temp_dir().join(format!("dds-dwg-extract-size-{}.dwg", std::process::id()));
        std::fs::write(&path, b"AC1032").expect("write fixture");
        let result = extract_file(&path.to_string_lossy(), 10, 1);
        let _ = std::fs::remove_file(&path);
        assert!(result.is_err());
        assert!(result.err().unwrap().contains("max_file_bytes"));
    }

    #[test]
    fn layout_names_are_stable() {
        assert_eq!(layout_name("*Model_Space", 1, &BTreeMap::new()), "Model");
        assert_eq!(
            layout_name("*Paper_Space", 1, &BTreeMap::new()),
            "Paper_Space"
        );
        assert_eq!(layout_kind("*Model_Space"), "model");
        assert_eq!(layout_kind("*Paper_Space0"), "paper");
    }
}
