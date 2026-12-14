//! Read-only scene contract for the DDS Canvas viewer (Phase C MVP).

use acadrust::objects::ObjectType;
use acadrust::{DwgReader, EntityType};
use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::path::Path;

pub const SCENE_FORMAT_VERSION: u32 = 3;
pub const SCENE_EXTRACTOR_VERSION: u32 = 70;
pub const SCENE_GEOMETRY_KINDS: [&str; 12] = [
    "line",
    "polyline",
    "point",
    "circle",
    "arc",
    "text",
    "fill",
    "rect",
    "wipeout",
    "wipeout_inverted",
    "image",
    "unsupported",
];
const MAX_DEPTH: usize = 32;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneLayer {
    pub name: String,
    pub color: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub aci: Option<u16>,
    pub visible: bool,
    pub plottable: bool,
    pub entity_count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneLayout {
    pub name: String,
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub paper_width_mm: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub paper_height_mm: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub paper_size: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub plot_rotation: Option<i16>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneGeometry {
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub points: Option<Vec<[f64; 2]>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub closed: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub center: Option<[f64; 2]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub radius: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub start_angle: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub end_angle: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub anchor: Option<[f64; 2]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub height: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rotation: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub image_ref: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default, JsonSchema)]
pub struct SceneTextLayout {
    pub halign: String,
    pub valign: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub attach: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub width: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub line_spacing: Option<f64>,
    pub width_factor: f64,
    pub oblique: f64,
    pub style: String,
    pub generation: i16,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct ScenePatternLine {
    pub angle: f64,
    pub base: [f64; 2],
    pub offset: [f64; 2],
    pub dashes: Vec<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneFillPattern {
    pub name: String,
    pub scale: f64,
    pub angle: f64,
    pub lines: Vec<ScenePatternLine>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneGradient {
    pub angle: f64,
    pub colors: Vec<(f64, String)>,
    pub name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default, JsonSchema)]
pub struct SceneFont {
    #[serde(skip_serializing_if = "String::is_empty")]
    pub style: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub family: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub file: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub kind: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub big_font: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneLineType {
    pub pattern: Vec<f64>,
    pub scale: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneUnderlay {
    pub file_path: String,
    pub page_name: String,
    pub insertion: [f64; 2],
    pub x_scale: f64,
    pub y_scale: f64,
    pub rotation: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clip: Option<Vec<[f64; 2]>>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default, JsonSchema)]
pub struct SceneClip {
    pub points: Vec<[f64; 2]>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneEntity {
    pub handle: String,
    pub kind: String,
    pub layer: String,
    pub color: String,
    pub draw_order: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub viewport_id: Option<i16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub model_units_per_paper: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clip: Option<SceneClip>,
    pub visible: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub aci: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub font: Option<SceneFont>,
    pub space: String,
    pub layout: String,
    pub block_path: Vec<String>,
    pub bbox: Option<Vec<f64>>,
    pub lineweight: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub line_type: Option<SceneLineType>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub underlay: Option<SceneUnderlay>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fill_pattern: Option<SceneFillPattern>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fill_gradient: Option<SceneGradient>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fill_loops: Option<Vec<Vec<[f64; 2]>>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hatch_loops: Option<Vec<Vec<[f64; 2]>>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text_paths: Option<Vec<Vec<[f64; 2]>>>,
    pub geometry: SceneGeometry,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text_layout: Option<SceneTextLayout>,
}

mod clip;
mod geometry;
mod proxy;
mod table;
mod viewport;
mod wireframe;
mod xref;

use geometry::{fill_gradient, fill_loops, fill_pattern, geometry};
use viewport::PaperViewport;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, JsonSchema)]
pub struct SceneArtifact {
    pub scene_format_version: u32,
    pub extractor_version: u32,
    pub file_sha256: String,
    pub acad_version: String,
    pub layouts: Vec<SceneLayout>,
    pub layers: Vec<SceneLayer>,
    pub entities: Vec<SceneEntity>,
    /// Precomputed grayscale colors aligned with `entities`.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub color_gray: Vec<String>,
    pub extents: Option<Vec<f64>>,
    pub paper_unit_mm: f64,
    pub drawing_units: String,
    pub plot_dpi: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clip: Option<SceneClip>,
    pub stats: BTreeMap<String, usize>,
}

fn layout_names(doc: &acadrust::CadDocument) -> BTreeMap<u64, String> {
    let mut result = BTreeMap::new();
    for object in doc.objects.values() {
        if let ObjectType::Layout(layout) = object {
            result.insert(layout.block_record.value(), layout.name.clone());
        }
    }
    result
}

fn layout_name(block: &str, handle: u64, names: &BTreeMap<u64, String>) -> String {
    if block == "*Model_Space" {
        "Model".to_string()
    } else {
        names
            .get(&handle)
            .cloned()
            .unwrap_or_else(|| block.trim_start_matches('*').to_string())
    }
}

fn layer_color(doc: &acadrust::CadDocument, layer: &str) -> String {
    doc.layers
        .get(layer)
        .and_then(|value| value.color.rgb())
        .map(|(r, g, b)| format!("#{r:02x}{g:02x}{b:02x}"))
        .unwrap_or_else(|| "#d8dee9".to_string())
}

pub(super) fn color_hex(
    doc: &acadrust::CadDocument,
    layer: &str,
    color: acadrust::types::Color,
) -> String {
    color
        .rgb()
        .map(|(r, g, b)| format!("#{r:02x}{g:02x}{b:02x}"))
        .unwrap_or_else(|| layer_color(doc, layer))
}

fn gray_hex(value: &str) -> String {
    let raw = value.trim_start_matches('#');
    if raw.len() != 6 {
        return value.to_string();
    }
    let Ok(number) = u32::from_str_radix(raw, 16) else {
        return value.to_string();
    };
    let red = (number >> 16) & 0xff;
    let green = (number >> 8) & 0xff;
    let blue = number & 0xff;
    let gray =
        ((red as f64 * 0.299 + green as f64 * 0.587 + blue as f64 * 0.114).round() as u32).min(255);
    format!("#{gray:02x}{gray:02x}{gray:02x}")
}

fn bbox(entity: &EntityType) -> Option<Vec<f64>> {
    let value = entity.as_entity().bounding_box();
    let values = [
        value.min.x,
        value.min.y,
        value.min.z,
        value.max.x,
        value.max.y,
        value.max.z,
    ];
    if values.iter().all(|item| item.is_finite()) {
        Some(values.to_vec())
    } else {
        None
    }
}

fn point2(point: &acadrust::types::Vector3) -> [f64; 2] {
    [point.x, point.y]
}

fn text_layout(entity: &EntityType) -> Option<SceneTextLayout> {
    match entity {
        EntityType::AttributeDefinition(attribute) => Some(SceneTextLayout {
            halign: format!("{:?}", attribute.horizontal_alignment),
            valign: format!("{:?}", attribute.vertical_alignment),
            attach: None,
            width: None,
            line_spacing: None,
            width_factor: if attribute.width_factor.is_finite() {
                attribute.width_factor
            } else {
                1.0
            },
            oblique: if attribute.oblique_angle.is_finite() {
                attribute.oblique_angle
            } else {
                0.0
            },
            style: attribute.text_style.clone(),
            generation: attribute.text_generation_flags,
        }),
        EntityType::Text(text) => Some(SceneTextLayout {
            halign: format!("{:?}", text.horizontal_alignment),
            valign: format!("{:?}", text.vertical_alignment),
            attach: None,
            width: None,
            line_spacing: None,
            width_factor: if text.width_factor.is_finite() {
                text.width_factor
            } else {
                1.0
            },
            oblique: if text.oblique_angle.is_finite() {
                text.oblique_angle
            } else {
                0.0
            },
            style: text.style.clone(),
            generation: text.generation_flags,
        }),
        EntityType::MText(text) => Some(SceneTextLayout {
            halign: String::new(),
            valign: String::new(),
            attach: Some(text.attachment_point as u8),
            width: if text.rectangle_width.is_finite() && text.rectangle_width > 0.0 {
                Some(text.rectangle_width)
            } else {
                None
            },
            line_spacing: Some(if text.line_spacing_factor.is_finite() {
                text.line_spacing_factor.clamp(0.25, 4.0)
            } else {
                1.0
            }),
            width_factor: 1.0,
            oblique: 0.0,
            style: text.style.clone(),
            generation: 0,
        }),
        _ => None,
    }
}

fn viewport_clip(
    doc: &acadrust::CadDocument,
    viewport: &acadrust::entities::Viewport,
) -> Option<Vec<[f64; 2]>> {
    let handle = viewport.clip_boundary_handle;
    if handle.is_null() {
        return None;
    }
    let entity = doc.get_entity(handle)?;
    let points: Vec<[f64; 2]> = match entity {
        EntityType::LwPolyline(polyline) => polyline
            .vertices
            .iter()
            .map(|vertex| [vertex.location.x, vertex.location.y])
            .collect(),
        EntityType::Polyline2D(polyline) => polyline
            .vertices
            .iter()
            .map(|vertex| [vertex.location.x, vertex.location.y])
            .collect(),
        EntityType::Polyline(polyline) => polyline
            .vertices
            .iter()
            .map(|vertex| [vertex.location.x, vertex.location.y])
            .collect(),
        EntityType::Circle(circle) => {
            let center = [circle.center.x, circle.center.y];
            let radius = circle.radius;
            (0..32)
                .map(|index| {
                    let angle = index as f64 * std::f64::consts::TAU / 32.0;
                    [
                        center[0] + radius * angle.cos(),
                        center[1] + radius * angle.sin(),
                    ]
                })
                .collect()
        }
        _ => return None,
    };
    (points.len() >= 3).then_some(points)
}

fn fallback_family(style: &str) -> &'static str {
    let value = style.to_lowercase();
    if value.contains("arial")
        || value.contains("narrow")
        || value.contains("fast")
        || value.contains("gefest")
    {
        "Arial Narrow"
    } else {
        "GOST 2.304 type A"
    }
}

pub(super) fn font_for_style(doc: &acadrust::CadDocument, style: &str) -> Option<SceneFont> {
    if style.is_empty() {
        return None;
    }
    let record = doc.text_styles.get(style);
    let (family, file, kind, big_font) = record
        .map(|value| {
            let family = (!value.true_type_font.is_empty()).then(|| value.true_type_font.clone());
            let file = (!value.font_file.is_empty()).then(|| value.font_file.clone());
            let kind = if value.is_shape_file {
                Some("shape".to_string())
            } else if !value.true_type_font.is_empty() {
                Some("ttf".to_string())
            } else if !value.font_file.is_empty() {
                Some("shx".to_string())
            } else {
                None
            };
            let big_font = (!value.big_font_file.is_empty()).then(|| value.big_font_file.clone());
            (family, file, kind, big_font)
        })
        .unwrap_or((None, None, None, None));
    let (family, file, kind, big_font) = if family.is_none() {
        let fallback = if file
            .as_deref()
            .map(|value| value.to_lowercase().contains("arial"))
            .unwrap_or(false)
        {
            "Arial"
        } else {
            fallback_family(style)
        };
        (Some(fallback.to_string()), file, kind, big_font)
    } else {
        (family, file, kind, big_font)
    };
    Some(SceneFont {
        style: style.to_string(),
        family,
        file,
        kind,
        big_font,
    })
}

fn scene_font(doc: &acadrust::CadDocument, entity: &EntityType) -> Option<SceneFont> {
    let style = match entity {
        EntityType::Text(text) => Some(text.style.clone()),
        EntityType::MText(text) => Some(text.style.clone()),
        EntityType::AttributeDefinition(attribute) => Some(attribute.text_style.clone()),
        EntityType::Shape(shape) => Some(shape.style_name.clone()),
        _ => None,
    }?;
    let style = if style.is_empty() {
        "Standard".to_string()
    } else {
        style
    };
    let record = doc.text_styles.get(&style);
    let (family, file, kind, big_font) = record
        .map(|value| {
            let family = if value.true_type_font.is_empty() {
                None
            } else {
                Some(value.true_type_font.clone())
            };
            let file = if value.font_file.is_empty() {
                None
            } else {
                Some(value.font_file.clone())
            };
            let kind = if value.is_shape_file {
                Some("shape".to_string())
            } else if !value.true_type_font.is_empty() {
                Some("ttf".to_string())
            } else if !value.font_file.is_empty() {
                Some("shx".to_string())
            } else {
                None
            };
            let big_font = if value.big_font_file.is_empty() {
                None
            } else {
                Some(value.big_font_file.clone())
            };
            (family, file, kind, big_font)
        })
        .unwrap_or((None, None, None, None));
    let (family, file, kind, big_font) = if family.is_none() {
        let fallback = if file
            .as_deref()
            .map(|value| value.to_lowercase().contains("arial"))
            .unwrap_or(false)
        {
            "Arial"
        } else {
            fallback_family(&style)
        };
        (Some(fallback.to_string()), file, kind, big_font)
    } else {
        (family, file, kind, big_font)
    };
    Some(SceneFont {
        style,
        family,
        file,
        kind,
        big_font,
    })
}

fn scene_line_type(doc: &acadrust::CadDocument, entity: &EntityType) -> Option<SceneLineType> {
    let common = entity.common();
    let mut name = common.linetype.clone();
    if name.is_empty() || name.eq_ignore_ascii_case("bylayer") {
        name = doc
            .layers
            .get(&common.layer)
            .map(|layer| layer.line_type.clone())
            .unwrap_or_default();
    }
    if name.is_empty()
        || name.eq_ignore_ascii_case("bylayer")
        || name.eq_ignore_ascii_case("byblock")
        || name.eq_ignore_ascii_case("continuous")
    {
        return None;
    }
    let line_type = doc.line_types.get(&name)?;
    let pattern: Vec<f64> = line_type
        .elements
        .iter()
        .map(|element| element.length)
        .filter(|value| value.is_finite() && value.abs() < 1e9)
        .take(64)
        .collect();
    if pattern.is_empty() || pattern.iter().all(|value| value.abs() < 1e-9) {
        return None;
    }
    let mut scale = common.linetype_scale * doc.header.linetype_scale;
    if !scale.is_finite() || scale <= 0.0 {
        scale = 1.0;
    }
    Some(SceneLineType { pattern, scale })
}

#[allow(clippy::too_many_arguments)]
fn dimension_tick_entities(
    doc: &acadrust::CadDocument,
    dimension: &acadrust::entities::Dimension,
) -> Vec<EntityType> {
    use acadrust::entities::{Dimension, Line};
    use acadrust::types::Vector3;

    let base = dimension.base();
    let Some(style) = doc.dim_styles.get(&base.style_name) else {
        return Vec::new();
    };
    let scale = style.dimscale.abs();
    let tick_name = style.dimblk1_name.to_ascii_uppercase();
    let tick_style = tick_name.contains("ARCHTICK")
        || tick_name.contains("OBLIQUE")
        || style.dimblk_name.to_ascii_uppercase().contains("ARCHTICK")
        || style.dimblk_name.to_ascii_uppercase().contains("OBLIQUE");
    let tick_size = if style.dimtsz > 0.0 {
        (style.dimtsz * scale).abs()
    } else {
        (style.dimasz * scale).abs()
    };
    if (!tick_style && style.dimtsz <= 0.0) || !tick_size.is_finite() || tick_size <= 0.0 {
        return Vec::new();
    }

    let (first, second, direction) = match dimension {
        Dimension::Linear(value) => {
            let direction = Vector3::new(value.rotation.cos(), value.rotation.sin(), 0.0);
            let project = |point: Vector3| {
                let offset = point - value.definition_point;
                value.definition_point + direction * offset.dot(&direction)
            };
            (
                project(value.first_point),
                project(value.second_point),
                direction,
            )
        }
        Dimension::Aligned(value) => {
            let direction = value.second_point - value.first_point;
            if direction.length_squared() <= 1e-20 {
                return Vec::new();
            }
            let direction = direction.normalize();
            let project = |point: Vector3| {
                let offset = point - value.definition_point;
                value.definition_point + direction * offset.dot(&direction)
            };
            (
                project(value.first_point),
                project(value.second_point),
                direction,
            )
        }
        _ => return Vec::new(),
    };

    let perpendicular = Vector3::new(-direction.y, direction.x, 0.0);
    let slash = Vector3::new(
        direction.x * std::f64::consts::FRAC_1_SQRT_2
            + perpendicular.x * std::f64::consts::FRAC_1_SQRT_2,
        direction.y * std::f64::consts::FRAC_1_SQRT_2
            + perpendicular.y * std::f64::consts::FRAC_1_SQRT_2,
        0.0,
    ) * (tick_size / 2.0);

    let mut result = Vec::with_capacity(2);
    for tip in [first, second] {
        let mut line = Line::from_points(tip - slash, tip + slash);
        line.common = base.common.clone();
        result.push(EntityType::Line(line));
    }
    result
}

pub(super) fn collect(
    doc: &acadrust::CadDocument,
    entity: &EntityType,
    space: &str,
    layout: &str,
    block_path: &[String],
    depth: usize,
    out: &mut Vec<SceneEntity>,
    host_path: &Path,
) {
    if depth > MAX_DEPTH || out.len() >= 2_000_000 {
        return;
    }
    if matches!(entity, EntityType::AttributeDefinition(_)) {
        // ATTDEF is a block template; actual values arrive as ATTRIB.
        return;
    }
    if matches!(entity, EntityType::MLine(_) | EntityType::MultiLeader(_)) {
        let parts = entity.explode();
        if !parts.is_empty() {
            for child in &parts {
                collect(
                    doc,
                    child,
                    space,
                    layout,
                    block_path,
                    depth + 1,
                    out,
                    host_path,
                );
            }
            return;
        }
    }
    if let EntityType::Insert(insert) = entity {
        if insert.is_minsert() {
            let instances = insert.instance_count();
            if instances > 10_000 {
                if let Some(record) = doc.block_records.get(&insert.block_name) {
                    let block_entities: Vec<EntityType> =
                        doc.entities_in_block(&record.name).cloned().collect();
                    let transform = insert.get_transform();
                    for (index, child) in block_entities.iter().enumerate() {
                        let mut child = child.clone();
                        child.as_entity_mut().apply_transform(&transform);
                        let mut path = block_path.to_vec();
                        path.push(insert.block_name.clone());
                        collect(doc, &child, space, layout, &path, depth + 1, out, host_path);
                        if let Some(last) = out.last_mut() {
                            if last.handle.is_empty() || last.handle == "Handle(0)" {
                                last.handle = format!(
                                    "{}:minsert:first:{index}",
                                    format!("{:?}", insert.common.handle)
                                );
                            }
                        }
                    }
                }
                return;
            }
            if instances <= 10_000 {
                if let Some(record) = doc.block_records.get(&insert.block_name) {
                    let block_entities: Vec<EntityType> =
                        doc.entities_in_block(&record.name).cloned().collect();
                    if !block_entities.is_empty() {
                        let handle = format!("{:?}", insert.common.handle);
                        for (index, child) in insert.explode(&block_entities).iter().enumerate() {
                            let mut path = block_path.to_vec();
                            path.push(insert.block_name.clone());
                            collect(doc, child, space, layout, &path, depth + 1, out, host_path);
                            if let Some(last) = out.last_mut() {
                                if last.handle.is_empty() || last.handle == "Handle(0)" {
                                    last.handle = format!("{handle}:minsert:{index}");
                                }
                            }
                        }
                    }
                }
            }
            return;
        }
        if xref::collect_xref(
            doc, host_path, insert, space, layout, block_path, depth, out,
        ) {
            return;
        }
        let handle = format!("{:?}", insert.common.handle);
        let mut exploded = insert.explode_from_document(doc);
        if let Some(record) = doc.block_records.get(&insert.block_name) {
            let block_entities: Vec<EntityType> =
                doc.entities_in_block(&record.name).cloned().collect();
            let expanded = insert.explode(&block_entities);
            if expanded.len() > exploded.len() {
                exploded = expanded;
            }
            if exploded.is_empty() && !block_entities.is_empty() {
                let transform = insert.get_transform();
                for (index, child) in block_entities.iter().enumerate() {
                    let mut child = child.clone();
                    child.as_entity_mut().apply_transform(&transform);
                    let mut path = block_path.to_vec();
                    path.push(insert.block_name.clone());
                    collect(doc, &child, space, layout, &path, depth + 1, out, host_path);
                    if let Some(last) = out.last_mut() {
                        if last.handle.is_empty() || last.handle == "Handle(0)" {
                            last.handle = format!("{}:raw:{index}", handle);
                        }
                    }
                }
                return;
            }
        }
        for (index, child) in exploded.iter().enumerate() {
            let mut path = block_path.to_vec();
            path.push(insert.block_name.clone());
            collect(doc, child, space, layout, &path, depth + 1, out, host_path);
            if let Some(last) = out.last_mut() {
                if last.handle.is_empty() || last.handle == "Handle(0)" {
                    last.handle = format!("{handle}:{index}");
                }
            }
        }
        for (index, attribute) in insert.attributes.iter().enumerate() {
            if attribute.value.is_empty() {
                continue;
            }
            let mut path = block_path.to_vec();
            path.push(insert.block_name.clone());
            let common = &attribute.common;
            let color = color_hex(doc, &common.layer, common.color);
            let lineweight = common.line_weight.millimeters().or_else(|| {
                doc.layers
                    .get(&common.layer)
                    .and_then(|layer| layer.line_weight.millimeters())
            });
            out.push(SceneEntity {
                handle: format!("{handle}:attrib:{index}"),
                kind: "ATTRIB".into(),
                layer: common.layer.clone(),
                color,
                draw_order: 0,
                viewport_id: None,
                model_units_per_paper: None,
                clip: None,
                visible: !common.invisible
                    && doc
                        .layers
                        .get(&common.layer)
                        .map(|layer| !layer.flags.off && !layer.flags.frozen)
                        .unwrap_or(true),
                aci: common.color.index(),
                font: (!attribute.text_style.is_empty()).then(|| SceneFont {
                    style: attribute.text_style.clone(),
                    family: Some(fallback_family(&attribute.text_style).to_string()),
                    file: None,
                    kind: None,
                    big_font: None,
                }),
                space: space.to_string(),
                layout: layout.to_string(),
                block_path: path,
                bbox: bbox(&EntityType::AttributeEntity(attribute.clone())),
                lineweight,
                line_type: None,
                underlay: None,
                fill_pattern: None,
                fill_gradient: None,
                fill_loops: None,
                hatch_loops: None,
                text_paths: None,
                geometry: SceneGeometry {
                    kind: "text".into(),
                    points: None,
                    closed: None,
                    center: None,
                    radius: None,
                    start_angle: None,
                    end_angle: None,
                    text: Some(crate::normalize_mtext(&attribute.value)),
                    anchor: Some(point2(&attribute.insertion_point)),
                    height: Some(attribute.height),
                    rotation: Some(attribute.rotation),
                    image_ref: None,
                },
                text_layout: None,
            });
        }
        return;
    }
    if let EntityType::Underlay(underlay) = entity {
        let (file_path, page_name) = match doc.objects.get(&underlay.definition_handle) {
            Some(acadrust::objects::ObjectType::UnderlayDefinition(value)) => {
                (value.file_path.clone(), value.page_name.clone())
            }
            _ => ("underlay".to_string(), String::new()),
        };
        let definition = format!("{file_path}#{page_name}");
        let common = &underlay.common;
        let color = color_hex(doc, &common.layer, common.color);
        let lineweight = common.line_weight.millimeters().or_else(|| {
            doc.layers
                .get(&common.layer)
                .and_then(|layer| layer.line_weight.millimeters())
        });
        let clip: Vec<[f64; 2]> = underlay
            .world_clip_boundary()
            .iter()
            .map(|point| [point.x, point.y])
            .collect();
        let geometry = if clip.len() >= 3 {
            SceneGeometry {
                kind: "image".into(),
                points: Some(clip.clone()),
                closed: Some(true),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: Some(definition),
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            }
        } else {
            SceneGeometry {
                kind: "text".into(),
                points: None,
                closed: None,
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: Some(format!("UNDERLAY {definition}")),
                anchor: Some([underlay.insertion_point.x, underlay.insertion_point.y]),
                height: Some(1.0),
                rotation: Some(underlay.rotation),
                image_ref: None,
            }
        };
        out.push(SceneEntity {
            handle: format!("{:?}", common.handle),
            kind: "UNDERLAY".into(),
            layer: common.layer.clone(),
            color,
            draw_order: 0,
            viewport_id: None,
            model_units_per_paper: None,
            clip: None,
            visible: !common.invisible
                && doc
                    .layers
                    .get(&common.layer)
                    .map(|layer| !layer.flags.off && !layer.flags.frozen)
                    .unwrap_or(true),
            aci: common.color.index(),
            font: None,
            space: space.to_string(),
            layout: layout.to_string(),
            block_path: block_path.to_vec(),
            bbox: bbox(entity),
            lineweight,
            line_type: scene_line_type(doc, entity),
            underlay: Some(SceneUnderlay {
                file_path: file_path.clone(),
                page_name: page_name.clone(),
                insertion: [underlay.insertion_point.x, underlay.insertion_point.y],
                x_scale: if underlay.x_scale.is_finite() && underlay.x_scale != 0.0 {
                    underlay.x_scale
                } else {
                    1.0
                },
                y_scale: if underlay.y_scale.is_finite() && underlay.y_scale != 0.0 {
                    underlay.y_scale
                } else {
                    1.0
                },
                rotation: if underlay.rotation.is_finite() {
                    underlay.rotation
                } else {
                    0.0
                },
                clip: if clip.len() >= 3 { Some(clip) } else { None },
            }),
            fill_pattern: None,
            fill_gradient: None,
            fill_loops: None,
            hatch_loops: None,
            text_paths: None,
            geometry,
            text_layout: None,
        });
        return;
    }
    if let Some(paths) = wireframe::paths(entity) {
        let common = entity.common();
        let color = color_hex(doc, &common.layer, common.color);
        let lineweight = common.line_weight.millimeters().or_else(|| {
            doc.layers
                .get(&common.layer)
                .and_then(|layer| layer.line_weight.millimeters())
        });
        let base_handle = format!("{:?}", common.handle);
        let visible = !common.invisible
            && doc
                .layers
                .get(&common.layer)
                .map(|layer| !layer.flags.off && !layer.flags.frozen)
                .unwrap_or(true);
        for (index, points) in paths.into_iter().enumerate() {
            out.push(SceneEntity {
                handle: format!("{base_handle}:wire:{index}"),
                kind: entity.as_entity().entity_type().to_string(),
                layer: common.layer.clone(),
                color: color.clone(),
                draw_order: 0,
                viewport_id: None,
                model_units_per_paper: None,
                clip: None,
                visible,
                aci: common.color.index(),
                font: None,
                space: space.to_string(),
                layout: layout.to_string(),
                block_path: block_path.to_vec(),
                bbox: Some(bbox_of_points(&points)),
                lineweight,
                line_type: None,
                underlay: None,
                fill_pattern: None,
                fill_gradient: None,
                fill_loops: None,
                hatch_loops: None,
                text_paths: None,
                geometry: SceneGeometry {
                    kind: "polyline".into(),
                    points: Some(points),
                    closed: None,
                    center: None,
                    radius: None,
                    start_angle: None,
                    end_angle: None,
                    text: None,
                    anchor: None,
                    height: None,
                    rotation: None,
                    image_ref: None,
                },
                text_layout: None,
            });
        }
        return;
    }
    if let EntityType::RasterImage(image) = entity {
        let common = &image.common;
        let color = color_hex(doc, &common.layer, common.color);
        let lineweight = common.line_weight.millimeters().or_else(|| {
            doc.layers
                .get(&common.layer)
                .and_then(|layer| layer.line_weight.millimeters())
        });
        let u = image.u_vector;
        let v = image.v_vector;
        let size = image.size;
        let p0 = image.insertion_point;
        let p1 = acadrust::types::Vector3::new(p0.x + u.x * size.x, p0.y + u.y * size.x, p0.z);
        let p2 = acadrust::types::Vector3::new(p1.x + v.x * size.y, p1.y + v.y * size.y, p1.z);
        let p3 = acadrust::types::Vector3::new(p0.x + v.x * size.y, p0.y + v.y * size.y, p0.z);
        let points = vec![[p0.x, p0.y], [p1.x, p1.y], [p2.x, p2.y], [p3.x, p3.y]];
        let xs: Vec<f64> = points.iter().map(|p| p[0]).collect();
        let ys: Vec<f64> = points.iter().map(|p| p[1]).collect();
        let bbox = vec![
            xs.iter().cloned().fold(f64::INFINITY, f64::min),
            ys.iter().cloned().fold(f64::INFINITY, f64::min),
            0.0,
            xs.iter().cloned().fold(f64::NEG_INFINITY, f64::max),
            ys.iter().cloned().fold(f64::NEG_INFINITY, f64::max),
            0.0,
        ];
        out.push(SceneEntity {
            handle: format!("{:?}", common.handle),
            kind: "IMAGE".into(),
            layer: common.layer.clone(),
            color,
            draw_order: 0,
            viewport_id: None,
            model_units_per_paper: None,
            clip: None,
            visible: !common.invisible,
            aci: common.color.index(),
            font: None,
            space: space.to_string(),
            layout: layout.to_string(),
            block_path: block_path.to_vec(),
            bbox: Some(bbox),
            lineweight,
            line_type: None,
            underlay: Some(SceneUnderlay {
                file_path: image.file_path.clone(),
                page_name: String::new(),
                insertion: [p0.x, p0.y],
                x_scale: (u.x * u.x + u.y * u.y).sqrt(),
                y_scale: (v.x * v.x + v.y * v.y).sqrt(),
                rotation: u.y.atan2(u.x),
                clip: Some(points.clone()),
            }),
            fill_pattern: None,
            fill_gradient: None,
            fill_loops: None,
            hatch_loops: None,
            text_paths: None,
            geometry: SceneGeometry {
                kind: "image".into(),
                points: Some(points),
                closed: Some(true),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            },
            text_layout: None,
        });
        return;
    }
    if let EntityType::Ole2Frame(ole) = entity {
        let common = &ole.common;
        let color = color_hex(doc, &common.layer, common.color);
        let lineweight = common.line_weight.millimeters().or_else(|| {
            doc.layers
                .get(&common.layer)
                .and_then(|layer| layer.line_weight.millimeters())
        });
        let x0 = ole.upper_left_corner.x.min(ole.lower_right_corner.x);
        let x1 = ole.upper_left_corner.x.max(ole.lower_right_corner.x);
        let y0 = ole.upper_left_corner.y.min(ole.lower_right_corner.y);
        let y1 = ole.upper_left_corner.y.max(ole.lower_right_corner.y);
        let image_ref = match ole.presentation() {
            Some(acadrust::entities::OlePresentation::Raster(bytes)) => store_image(&bytes),
            Some(acadrust::entities::OlePresentation::Emf(bytes)) => store_payload(&bytes, "emf"),
            Some(acadrust::entities::OlePresentation::Wmf(bytes)) => store_payload(&bytes, "wmf"),
            _ => None,
        };
        out.push(SceneEntity {
            handle: format!("{:?}", common.handle),
            kind: "OLE2FRAME".into(),
            layer: common.layer.clone(),
            color,
            draw_order: 0,
            viewport_id: None,
            model_units_per_paper: None,
            clip: None,
            visible: !common.invisible,
            aci: common.color.index(),
            font: None,
            space: space.to_string(),
            layout: layout.to_string(),
            block_path: block_path.to_vec(),
            bbox: Some(vec![x0, y0, 0.0, x1, y1, 0.0]),
            lineweight,
            line_type: None,
            underlay: None,
            fill_pattern: None,
            fill_gradient: None,
            fill_loops: None,
            hatch_loops: None,
            text_paths: None,
            geometry: SceneGeometry {
                kind: "image".into(),
                points: Some(vec![[x0, y0], [x1, y0], [x1, y1], [x0, y1]]),
                closed: Some(true),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref,
            },
            text_layout: None,
        });
        return;
    }
    if let EntityType::Extended(extended) = entity {
        if let Some(data) = extended.common.graphic_data.as_deref() {
            proxy::collect_proxy(&extended.common, data, space, layout, block_path, out);
        }
        return;
    }
    if let EntityType::Table(table) = entity {
        table::collect_table(doc, table, space, layout, block_path, depth, host_path, out);
        return;
    }
    if let EntityType::Dimension(dimension) = entity {
        let block_name = dimension.base().block_name.clone();
        if !block_name.is_empty() {
            let mut path = block_path.to_vec();
            path.push(block_name.clone());
            let children: Vec<EntityType> = doc.entities_in_block(&block_name).cloned().collect();
            if !children.is_empty() {
                for child in &children {
                    collect(doc, child, space, layout, &path, depth + 1, out, host_path);
                }
                for tick in dimension_tick_entities(doc, dimension) {
                    collect(doc, &tick, space, layout, &path, depth + 1, out, host_path);
                }
                return;
            }
        }
        // Some dimensions have no anonymous block (or its handle is
        // missing). Explode the dimension itself into lines/text so the
        // viewer still shows the measurement.
        for part in entity.flatten() {
            collect(
                doc,
                &part,
                space,
                layout,
                block_path,
                depth + 1,
                out,
                host_path,
            );
        }
        for tick in dimension_tick_entities(doc, dimension) {
            collect(
                doc,
                &tick,
                space,
                layout,
                block_path,
                depth + 1,
                out,
                host_path,
            );
        }
        return;
    }
    let mut entity_geometry = geometry(entity);
    if let EntityType::Viewport(viewport) = entity {
        if let Some(clip) = viewport_clip(doc, viewport) {
            entity_geometry.points = Some(clip);
            entity_geometry.closed = Some(true);
        }
    }
    let hatch_loops = fill_loops(doc, entity);
    if entity_geometry.kind == "fill" {
        if let Some(first) = hatch_loops.as_ref().and_then(|loops| loops.first()) {
            if entity_geometry
                .points
                .as_ref()
                .is_none_or(|points| points.len() < 3)
            {
                entity_geometry.points = Some(first.clone());
            }
        } else {
            return;
        }
    }
    let common = entity.common();
    if common.invisible {
        return;
    }
    let color = color_hex(doc, &common.layer, common.color);
    let lineweight = common.line_weight.millimeters().or_else(|| {
        doc.layers
            .get(&common.layer)
            .and_then(|layer| layer.line_weight.millimeters())
    });
    let model_units_per_paper = if let EntityType::Viewport(viewport) = entity {
        if viewport.height.is_finite()
            && viewport.height > 0.0
            && viewport.view_height.is_finite()
            && viewport.view_height > 0.0
        {
            Some(viewport.view_height / viewport.height)
        } else {
            None
        }
    } else {
        None
    };
    let entity_handle = if let EntityType::Viewport(viewport) = entity {
        format!("viewport:{}", viewport.id)
    } else if common.handle.value() == 0 {
        block_path
            .last()
            .map(|_| "Handle(0)".to_string())
            .unwrap_or_else(|| "Handle(0)".to_string())
    } else {
        format!("{:?}", common.handle)
    };
    out.push(SceneEntity {
        handle: entity_handle,
        kind: entity.as_entity().entity_type().to_string(),
        layer: common.layer.clone(),
        color,
        draw_order: 0,
        viewport_id: None,
        model_units_per_paper,
        clip: None,
        visible: !common.invisible
            && doc
                .layers
                .get(&common.layer)
                .map(|layer| !layer.flags.off && !layer.flags.frozen)
                .unwrap_or(true),
        aci: common.color.index(),
        font: scene_font(doc, entity),
        space: space.to_string(),
        layout: layout.to_string(),
        block_path: block_path.to_vec(),
        bbox: bbox(entity),
        lineweight,
        line_type: scene_line_type(doc, entity),
        underlay: None,
        fill_pattern: fill_pattern(entity),
        fill_gradient: fill_gradient(entity),
        fill_loops: hatch_loops.clone(),
        hatch_loops,
        text_paths: None,
        geometry: entity_geometry,
        text_layout: text_layout(entity),
    });
}

fn finite_point(point: [f64; 2]) -> bool {
    point[0].is_finite() && point[1].is_finite()
}

fn finite_points(points: &[[f64; 2]], minimum: usize) -> bool {
    points.len() >= minimum && points.iter().all(|point| finite_point(*point))
}

fn finite_loop(loop_points: &[[f64; 2]]) -> bool {
    finite_points(loop_points, 3)
}

fn plausible_bbox(values: &[f64]) -> bool {
    values.len() == 6
        && values
            .iter()
            .all(|value| value.is_finite() && value.abs() < 1e15)
        && values[0] <= values[3]
        && values[1] <= values[4]
        && values[2] <= values[5]
}

fn sanitize_entity(entity: &mut SceneEntity) -> bool {
    if let Some(values) = &entity.bbox {
        if !plausible_bbox(values) {
            entity.bbox = None;
        }
    }
    if let Some(clip) = &entity.clip {
        if !finite_loop(&clip.points) {
            entity.clip = None;
        }
    }
    if let Some(scale) = entity.model_units_per_paper {
        if !scale.is_finite() || scale <= 0.0 {
            entity.model_units_per_paper = None;
        }
    }
    if let Some(lineweight) = entity.lineweight {
        if !lineweight.is_finite() || lineweight < 0.0 {
            entity.lineweight = None;
        }
    }
    if let Some(loops) = &mut entity.fill_loops {
        loops.retain(|loop_points| finite_loop(loop_points));
        if loops.is_empty() {
            entity.fill_loops = None;
        }
    }
    if let Some(loops) = &mut entity.hatch_loops {
        loops.retain(|loop_points| finite_loop(loop_points));
        if loops.is_empty() {
            entity.hatch_loops = None;
        }
    }
    if let Some(pattern) = &mut entity.fill_pattern {
        let valid = pattern.scale.is_finite()
            && pattern.scale > 0.0
            && pattern.angle.is_finite()
            && pattern.lines.iter().all(|line| {
                line.angle.is_finite()
                    && finite_point(line.base)
                    && finite_point(line.offset)
                    && line.dashes.iter().all(|value| value.is_finite())
            });
        if !valid {
            entity.fill_pattern = None;
        }
    }
    if (entity.geometry.kind == "fill"
        || entity.geometry.kind == "wipeout"
        || entity.geometry.kind == "wipeout_inverted")
        && !finite_points(entity.geometry.points.as_deref().unwrap_or(&[]), 3)
    {
        if let Some(first) = entity.fill_loops.as_ref().and_then(|loops| loops.first()) {
            entity.geometry.points = Some(first.clone());
        }
    }
    let geometry = &entity.geometry;
    match geometry.kind.as_str() {
        "line" | "polyline" => finite_points(geometry.points.as_deref().unwrap_or(&[]), 2),
        "point" => finite_points(geometry.points.as_deref().unwrap_or(&[]), 1),
        "fill" | "wipeout" | "wipeout_inverted" => {
            finite_points(geometry.points.as_deref().unwrap_or(&[]), 3)
        }
        "rect" => finite_points(geometry.points.as_deref().unwrap_or(&[]), 2),
        "image" => finite_points(geometry.points.as_deref().unwrap_or(&[]), 3),
        "circle" | "arc" => {
            geometry.center.is_some_and(finite_point)
                && geometry
                    .radius
                    .is_some_and(|radius| radius.is_finite() && radius > 0.0)
        }
        "text" => {
            geometry.anchor.is_some_and(finite_point)
                && geometry
                    .height
                    .is_some_and(|height| height.is_finite() && height > 0.0)
        }
        "unsupported" => true,
        _ => false,
    }
}

pub(super) fn bbox_of_points(points: &[[f64; 2]]) -> Vec<f64> {
    let mut min_x = f64::INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for point in points {
        min_x = min_x.min(point[0]);
        min_y = min_y.min(point[1]);
        max_x = max_x.max(point[0]);
        max_y = max_y.max(point[1]);
    }
    vec![min_x, min_y, 0.0, max_x, max_y, 0.0]
}

fn drawing_extents(doc: &acadrust::CadDocument, entities: &[SceneEntity]) -> Option<[f64; 4]> {
    let min = doc.header.model_space_extents_min;
    let max = doc.header.model_space_extents_max;
    if [min.x, min.y, max.x, max.y]
        .iter()
        .all(|value| value.is_finite() && value.abs() < 1e15)
        && min.x <= max.x
        && min.y <= max.y
        && (max.x - min.x).abs() > 1e-9
        && (max.y - min.y).abs() > 1e-9
    {
        return Some([min.x, min.y, max.x, max.y]);
    }
    let mut extents: Option<[f64; 4]> = None;
    for entity in entities {
        if entity.kind == "RAY" || entity.kind == "XLINE" {
            continue;
        }
        if let Some(bbox) = entity.bbox.as_deref() {
            if !plausible_bbox(bbox) {
                continue;
            }
            extents = Some(match extents {
                None => [bbox[0], bbox[1], bbox[3], bbox[4]],
                Some(value) => [
                    value[0].min(bbox[0]),
                    value[1].min(bbox[1]),
                    value[2].max(bbox[3]),
                    value[3].max(bbox[4]),
                ],
            });
        }
    }
    extents
}

fn clip_infinite_lines(entities: &mut [SceneEntity], rect: [f64; 4]) {
    let width = (rect[2] - rect[0]).abs().max(1.0);
    let height = (rect[3] - rect[1]).abs().max(1.0);
    let reach = width.max(height) * 8.0 + 1.0;
    for entity in entities {
        if entity.kind != "RAY" && entity.kind != "XLINE" {
            continue;
        }
        let Some(points) = entity.geometry.points.as_deref() else {
            continue;
        };
        if points.len() < 2 {
            continue;
        }
        let (a, b) = (points[0], points[1]);
        let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
        let length = (dx * dx + dy * dy).sqrt();
        if length < 1e-12 {
            entity.geometry.points = None;
            continue;
        }
        let (ux, uy) = (dx / length, dy / length);
        let start = if entity.kind == "XLINE" {
            [a[0] - ux * reach, a[1] - uy * reach]
        } else {
            a
        };
        let end = [a[0] + ux * reach, a[1] + uy * reach];
        entity.geometry.points =
            crate::scene::clip::clip_segment_rect(start, end, rect).map(|segment| segment.to_vec());
    }
}

fn asset_cache_dir() -> std::path::PathBuf {
    std::env::var_os("DDS_DWG_ASSET_CACHE")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|| std::env::temp_dir().join("dds-dwg-assets"))
}

fn store_payload(bytes: &[u8], extension: &str) -> Option<String> {
    if bytes.is_empty() || bytes.len() > 32 * 1024 * 1024 {
        return None;
    }
    let digest = Sha256::digest(bytes);
    let name = format!("{digest:x}.{extension}");
    let dir = asset_cache_dir();
    if std::fs::create_dir_all(&dir).is_err() {
        return None;
    }
    let path = dir.join(&name);
    if !path.exists() && std::fs::write(&path, bytes).is_err() {
        return None;
    }
    Some(name)
}

fn store_image(bytes: &[u8]) -> Option<String> {
    let extension = if bytes.starts_with(b"\x89PNG") {
        "png"
    } else if bytes.starts_with(b"\xff\xd8\xff") {
        "jpg"
    } else if bytes.starts_with(b"GIF8") {
        "gif"
    } else {
        "bmp"
    };
    store_payload(bytes, extension)
}

#[allow(dead_code)]
fn data_uri(bytes: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for chunk in bytes.chunks(3) {
        let a = chunk[0] as u32;
        let b = chunk.get(1).copied().unwrap_or(0) as u32;
        let c = chunk.get(2).copied().unwrap_or(0) as u32;
        let value = (a << 16) | (b << 8) | c;
        out.push(TABLE[((value >> 18) & 63) as usize] as char);
        out.push(TABLE[((value >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 {
            TABLE[((value >> 6) & 63) as usize] as char
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            TABLE[(value & 63) as usize] as char
        } else {
            '='
        });
    }
    let prefix = if bytes.starts_with(b"\x89PNG") {
        "data:image/png;base64,"
    } else if bytes.starts_with(b"\xff\xd8\xff") {
        "data:image/jpeg;base64,"
    } else if bytes.starts_with(b"GIF8") {
        "data:image/gif;base64,"
    } else {
        "data:image/bmp;base64,"
    };
    format!("{prefix}{out}")
}

pub fn scene_schema() -> String {
    let schema = schemars::schema_for!(SceneArtifact);
    let mut value = serde_json::to_value(schema).unwrap_or_default();
    if let Some(object) = value.as_object_mut() {
        object.insert(
            "x-dds-scene-format-version".into(),
            serde_json::json!(SCENE_FORMAT_VERSION),
        );
        object.insert(
            "x-dds-extractor-version".into(),
            serde_json::json!(SCENE_EXTRACTOR_VERSION),
        );
        object.insert(
            "x-dds-geometry-kinds".into(),
            serde_json::json!(SCENE_GEOMETRY_KINDS),
        );
    }
    serde_json::to_string_pretty(&value).unwrap_or_else(|_| "{}".to_string())
}

pub fn extract_scene_file(path: &str, max_entities: usize) -> Result<SceneArtifact, String> {
    extract_scene_file_layout(path, max_entities, None)
}

#[derive(Clone)]
struct LayoutPaper {
    width_mm: f64,
    height_mm: f64,
    size_name: String,
    rotation: i16,
}

fn layout_paper_map(doc: &acadrust::CadDocument) -> BTreeMap<u64, LayoutPaper> {
    let mut result = BTreeMap::new();
    for object in doc.objects.values() {
        if let ObjectType::Layout(layout) = object {
            result.insert(
                layout.block_record.value(),
                LayoutPaper {
                    width_mm: layout.paper_width,
                    height_mm: layout.paper_height,
                    size_name: layout.paper_size.clone(),
                    rotation: layout.plot_rotation,
                },
            );
        }
    }
    result
}

pub fn extract_scene_file_layout(
    path: &str,
    max_entities: usize,
    only_layout: Option<&str>,
) -> Result<SceneArtifact, String> {
    xref::reset_stats();
    let bytes = std::fs::read(path).map_err(|err| err.to_string())?;
    let sha = format!("{:x}", Sha256::digest(&bytes));
    let version = String::from_utf8_lossy(&bytes[..bytes.len().min(6)])
        .trim_end_matches('\0')
        .to_string();
    let mut reader = DwgReader::from_file(Path::new(path)).map_err(|err| err.to_string())?;
    let doc = reader.read().map_err(|err| err.to_string())?;
    let names = layout_names(&doc);
    let paper_by_block = layout_paper_map(&doc);
    let layouts = doc
        .block_records
        .iter()
        .filter(|record| record.name == "*Model_Space" || record.name.starts_with("*Paper_Space"))
        .map(|record| {
            let paper = paper_by_block.get(&record.handle.value());
            SceneLayout {
                name: layout_name(&record.name, record.handle.value(), &names),
                kind: if record.name == "*Model_Space" {
                    "model".into()
                } else {
                    "paper".into()
                },
                paper_width_mm: paper
                    .filter(|value| value.width_mm.is_finite() && value.width_mm > 0.0)
                    .map(|value| value.width_mm),
                paper_height_mm: paper
                    .filter(|value| value.height_mm.is_finite() && value.height_mm > 0.0)
                    .map(|value| value.height_mm),
                paper_size: paper
                    .map(|value| value.size_name.clone())
                    .filter(|value| !value.is_empty()),
                plot_rotation: paper.map(|value| value.rotation),
            }
        })
        .collect::<Vec<_>>();
    let target_layout: Option<String> = match only_layout {
        Some("auto") => layouts
            .iter()
            .find(|layout| layout.kind == "paper")
            .or_else(|| layouts.iter().find(|layout| layout.kind == "model"))
            .map(|layout| layout.name.clone()),
        Some(value) => Some(value.to_string()),
        None => None,
    };
    let mut layers = BTreeMap::<String, SceneLayer>::new();
    for layer in doc.layers.iter() {
        layers.insert(
            layer.name.clone(),
            SceneLayer {
                name: layer.name.clone(),
                color: layer
                    .color
                    .rgb()
                    .map(|(r, g, b)| format!("#{r:02x}{g:02x}{b:02x}"))
                    .unwrap_or_else(|| "#d8dee9".to_string()),
                aci: layer.color.index(),
                visible: !layer.flags.off && !layer.flags.frozen,
                plottable: layer.is_plottable,
                entity_count: 0,
            },
        );
    }
    let mut paper_viewports = BTreeMap::<String, Vec<PaperViewport>>::new();
    for record in doc.block_records.iter() {
        if !record.name.starts_with("*Paper_Space") {
            continue;
        }
        let layout = layout_name(&record.name, record.handle.value(), &names);
        for entity in doc.entities_in_block(&record.name) {
            if let EntityType::Viewport(viewport) = entity {
                if !viewport.status.is_on || viewport.status.is_off {
                    continue;
                }
                let vp = PaperViewport {
                    id: viewport.id,
                    center: [viewport.center.x, viewport.center.y],
                    width: viewport.width,
                    height: viewport.height,
                    view_center: [viewport.view_center.x, viewport.view_center.y],
                    view_target: [viewport.view_target.x, viewport.view_target.y],
                    view_height: viewport.view_height,
                    twist: if viewport.twist_angle.is_finite() {
                        viewport.twist_angle
                    } else {
                        0.0
                    },
                    clip: viewport_clip(&doc, viewport).filter(|points| {
                        let left = viewport.center.x - viewport.width / 2.0 - 1e-3;
                        let right = viewport.center.x + viewport.width / 2.0 + 1e-3;
                        let bottom = viewport.center.y - viewport.height / 2.0 - 1e-3;
                        let top = viewport.center.y + viewport.height / 2.0 + 1e-3;
                        points.iter().all(|point| {
                            point[0] >= left
                                && point[0] <= right
                                && point[1] >= bottom
                                && point[1] <= top
                        })
                    }),
                };
                if vp.valid() {
                    paper_viewports.entry(layout.clone()).or_default().push(vp);
                }
            }
        }
    }
    let mut entities = Vec::new();
    let paper_reserve = if target_layout
        .as_deref()
        .is_some_and(|layout| layout != "Model")
    {
        max_entities / 4
    } else {
        0
    };
    let mut collection_truncated = 0usize;
    for record in doc.block_records.iter() {
        let is_model = record.name == "*Model_Space";
        if !is_model && !record.name.starts_with("*Paper_Space") {
            continue;
        }
        let layout = layout_name(&record.name, record.handle.value(), &names);
        let space = if is_model { "model" } else { "paper" };
        // Paper blocks keep a reserve so a large model cannot consume the
        // whole entity budget before paper title blocks are collected.
        let block_cap = if max_entities == 0 {
            usize::MAX
        } else if is_model {
            max_entities
        } else {
            max_entities + paper_reserve
        };
        for entity in doc.entities_in_block(&record.name) {
            if entities.len() >= block_cap {
                collection_truncated += 1;
                break;
            }
            collect(
                &doc,
                entity,
                space,
                &layout,
                &[],
                0,
                &mut entities,
                Path::new(path),
            );
        }
    }
    if let Some(rect) = drawing_extents(&doc, &entities) {
        clip_infinite_lines(&mut entities, rect);
    }
    let model_entities = entities
        .iter()
        .filter(|entity| entity.layout == "Model")
        .cloned()
        .collect::<Vec<_>>();
    let mut viewport_truncated = false;
    let viewport_cap = if max_entities == 0 {
        usize::MAX
    } else {
        max_entities + paper_reserve
    };
    'paper: for (layout, viewports) in &paper_viewports {
        for viewport in viewports {
            for entity in &model_entities {
                if entities.len() >= viewport_cap {
                    viewport_truncated = true;
                    break 'paper;
                }
                for mut transformed in viewport.transform_entity(entity) {
                    if entities.len() >= viewport_cap {
                        viewport_truncated = true;
                        break 'paper;
                    }
                    transformed.layout = layout.clone();
                    entities.push(transformed);
                }
            }
        }
    }
    if let Some(target) = target_layout.as_deref() {
        entities.retain(|entity| entity.layout == target);
    }
    let before_sanitize = entities.len();
    entities.retain_mut(sanitize_entity);
    let invalid_entities = before_sanitize - entities.len();
    let mut truncated_entities = collection_truncated;
    if viewport_truncated {
        truncated_entities += 1;
    }
    if max_entities > 0 && entities.len() > max_entities {
        truncated_entities += entities.len() - max_entities;
        entities.truncate(max_entities);
    }
    let mut extents: Option<[f64; 6]> = None;
    for entity in &entities {
        if let Some(layer) = layers.get_mut(&entity.layer) {
            layer.entity_count += 1;
        }
        if entity.geometry.kind != "unsupported" {
            if let Some(values) = &entity.bbox {
                if plausible_bbox(values) {
                    extents = Some(match extents {
                        None => [
                            values[0], values[1], values[2], values[3], values[4], values[5],
                        ],
                        Some(current) => [
                            current[0].min(values[0]),
                            current[1].min(values[1]),
                            current[2].min(values[2]),
                            current[3].max(values[3]),
                            current[4].max(values[4]),
                            current[5].max(values[5]),
                        ],
                    });
                }
            }
        }
    }
    let mut used_handles = std::collections::HashSet::<String>::new();
    for (index, entity) in entities.iter_mut().enumerate() {
        entity.draw_order = index as u32;
        let base = entity.handle.clone();
        let mut candidate = base.clone();
        let mut suffix = 1usize;
        while !used_handles.insert(candidate.clone()) {
            candidate = format!("{base}#{suffix}");
            suffix += 1;
        }
        entity.handle = candidate;
    }
    let xref_records = doc
        .block_records
        .iter()
        .filter(|record| record.flags.is_xref || record.flags.is_external)
        .count();
    let xref_unloaded = doc
        .block_records
        .iter()
        .filter(|record| record.flags.is_xref_unloaded)
        .count();
    let xref_external = doc
        .block_records
        .iter()
        .filter(|record| record.flags.is_xref || record.flags.is_external)
        .count();
    let xref_missing = doc
        .block_records
        .iter()
        .filter(|record| {
            (record.flags.is_xref || record.flags.is_external)
                && (record.flags.is_xref_unloaded || record.xref_path.is_empty())
        })
        .count();
    let (xref_resolved, xref_failed) = xref::stats();
    let mut stats = BTreeMap::new();
    stats.insert("entities".to_string(), entities.len());
    stats.insert("xref_resolved".to_string(), xref_resolved);
    stats.insert("xref_failed".to_string(), xref_failed);
    stats.insert("xref_records".to_string(), xref_records);
    stats.insert("xref_unloaded".to_string(), xref_unloaded);
    stats.insert("xref_external".to_string(), xref_external);
    stats.insert("xref_missing".to_string(), xref_missing);
    stats.insert("layouts".to_string(), layouts.len());
    stats.insert("layers".to_string(), layers.len());
    stats.insert("truncated_entities".to_string(), truncated_entities);
    stats.insert(
        "viewport_truncated".to_string(),
        usize::from(viewport_truncated),
    );
    stats.insert("invalid_entities".to_string(), invalid_entities);
    stats.insert(
        "unsupported_entities".to_string(),
        entities
            .iter()
            .filter(|entity| entity.geometry.kind == "unsupported")
            .count(),
    );
    Ok(SceneArtifact {
        scene_format_version: SCENE_FORMAT_VERSION,
        extractor_version: SCENE_EXTRACTOR_VERSION,
        file_sha256: sha,
        acad_version: version,
        layouts,
        layers: layers.into_values().collect(),
        color_gray: entities
            .iter()
            .map(|entity| gray_hex(&entity.color))
            .collect(),
        entities,
        extents: extents.map(|value| value.to_vec()),
        paper_unit_mm: if doc.header.measurement == 1 {
            1.0
        } else {
            25.4
        },
        clip: None,
        plot_dpi: std::env::var("DDS_PLOT_DPI")
            .or_else(|_| std::env::var("DDS_DWG_PLOT_DPI"))
            .ok()
            .and_then(|value| value.parse().ok())
            .filter(|value| *value > 0)
            .unwrap_or(96),
        drawing_units: match doc.header.insertion_units {
            1 => "in",
            2 => "ft",
            3 => "mi",
            4 => "mm",
            5 => "cm",
            6 => "m",
            7 => "km",
            8 => "µin",
            9 => "mil",
            10 => "yd",
            11 => "Å",
            12 => "nm",
            13 => "µm",
            14 => "dm",
            15 => "dam",
            16 => "hm",
            17 => "Gm",
            18 => "au",
            19 => "ly",
            20 => "pc",
            21 => "US-ft",
            22 => "US-in",
            23 => "US-yd",
            24 => "US-mi",
            _ => "ед.",
        }
        .to_string(),
        stats,
    })
}

/// Lightweight metadata extraction: layouts/layers/extents without scene
/// entity/geometry construction or block explosion.
pub fn extract_meta_file(path: &str) -> Result<serde_json::Value, String> {
    let bytes = std::fs::read(path).map_err(|err| err.to_string())?;
    let sha = format!("{:x}", Sha256::digest(&bytes));
    let version = String::from_utf8_lossy(&bytes[..bytes.len().min(6)])
        .trim_end_matches('\0')
        .to_string();
    let mut reader = DwgReader::from_file(Path::new(path)).map_err(|err| err.to_string())?;
    let doc = reader.read().map_err(|err| err.to_string())?;
    let names = layout_names(&doc);
    let paper_by_block = layout_paper_map(&doc);
    let layouts: Vec<SceneLayout> = doc
        .block_records
        .iter()
        .filter(|record| record.name == "*Model_Space" || record.name.starts_with("*Paper_Space"))
        .map(|record| {
            let paper = paper_by_block.get(&record.handle.value());
            SceneLayout {
                name: layout_name(&record.name, record.handle.value(), &names),
                kind: if record.name == "*Model_Space" {
                    "model".into()
                } else {
                    "paper".into()
                },
                paper_width_mm: paper
                    .filter(|v| v.width_mm.is_finite() && v.width_mm > 0.0)
                    .map(|v| v.width_mm),
                paper_height_mm: paper
                    .filter(|v| v.height_mm.is_finite() && v.height_mm > 0.0)
                    .map(|v| v.height_mm),
                paper_size: paper.map(|v| v.size_name.clone()).filter(|v| !v.is_empty()),
                plot_rotation: paper.map(|v| v.rotation),
            }
        })
        .collect();
    let mut layer_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut layout_extents: BTreeMap<String, [f64; 6]> = BTreeMap::new();
    for record in doc.block_records.iter() {
        if record.name != "*Model_Space" && !record.name.starts_with("*Paper_Space") {
            continue;
        }
        let layout = layout_name(&record.name, record.handle.value(), &names);
        for entity in doc.entities_in_block(&record.name) {
            *layer_counts
                .entry(entity.common().layer.clone())
                .or_default() += 1;
            let bbox = entity.as_entity().bounding_box();
            let values = [
                bbox.min.x, bbox.min.y, bbox.min.z, bbox.max.x, bbox.max.y, bbox.max.z,
            ];
            if !values.iter().all(|v| v.is_finite()) {
                continue;
            }
            let entry = layout_extents.entry(layout.clone()).or_insert([
                f64::INFINITY,
                f64::INFINITY,
                f64::INFINITY,
                f64::NEG_INFINITY,
                f64::NEG_INFINITY,
                f64::NEG_INFINITY,
            ]);
            entry[0] = entry[0].min(values[0]);
            entry[1] = entry[1].min(values[1]);
            entry[2] = entry[2].min(values[2]);
            entry[3] = entry[3].max(values[3]);
            entry[4] = entry[4].max(values[4]);
            entry[5] = entry[5].max(values[5]);
        }
    }
    let layers: Vec<SceneLayer> = doc
        .layers
        .iter()
        .map(|layer| SceneLayer {
            name: layer.name.clone(),
            color: layer
                .color
                .rgb()
                .map(|(r, g, b)| format!("#{r:02x}{g:02x}{b:02x}"))
                .unwrap_or_else(|| "#d8dee9".into()),
            aci: layer.color.index(),
            visible: !layer.flags.off && !layer.flags.frozen,
            plottable: layer.is_plottable,
            entity_count: *layer_counts.get(&layer.name).unwrap_or(&0),
        })
        .collect();
    let mut total: Option<[f64; 6]> = None;
    let mut le_json = serde_json::Map::new();
    for (name, rect) in &layout_extents {
        le_json.insert(name.clone(), serde_json::json!(rect));
        total = Some(match total {
            None => *rect,
            Some(t) => [
                t[0].min(rect[0]),
                t[1].min(rect[1]),
                t[2].min(rect[2]),
                t[3].max(rect[3]),
                t[4].max(rect[4]),
                t[5].max(rect[5]),
            ],
        });
    }
    Ok(serde_json::json!({
        "meta_version": 1,
        "file_sha256": sha,
        "acad_version": version,
        "layouts": layouts,
        "layers": layers,
        "extents": total,
        "layout_extents": le_json,
        "paper_unit_mm": if doc.header.measurement == 1 { 1.0 } else { 25.4 },
        "drawing_units": "ед.",
        "plot_dpi": std::env::var("DDS_PLOT_DPI").ok().and_then(|v| v.parse().ok()).filter(|v| *v > 0).unwrap_or(96),
        "stats": { "entities": layer_counts.values().sum::<usize>() },
    }))
}

#[cfg(test)]
mod tests {
    use super::clip::{clip_loop_polygon, clip_polyline_polygon};
    use super::geometry::{append_bulge_polyline, de_boor_point};
    use super::*;
    use acadrust::entities::hatch::PolylineEdge;
    use acadrust::entities::Table;
    use acadrust::types::Vector3;

    #[test]
    fn de_boor_samples_nurbs_line_and_rational_arc() {
        let line = de_boor_point(
            &[[0.0, 0.0], [10.0, 0.0]],
            &[1.0, 1.0],
            &[0.0, 0.0, 1.0, 1.0],
            1,
            0.5,
        )
        .expect("line sample");
        assert!((line[0] - 5.0).abs() < 1e-9);
        assert!(line[1].abs() < 1e-9);

        let quarter = std::f64::consts::FRAC_1_SQRT_2;
        let arc = de_boor_point(
            &[[1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
            &[1.0, quarter, 1.0],
            &[0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
            2,
            0.5,
        )
        .expect("arc sample");
        assert!((arc[0] - quarter).abs() < 1e-9);
        assert!((arc[1] - quarter).abs() < 1e-9);
        assert!(de_boor_point(&[[0.0, 0.0]], &[1.0], &[0.0, 1.0], 1, 0.5).is_none());
    }

    #[test]
    fn viewport_clip_clips_segments_and_polygons() {
        let bounds = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]];
        let clipped = clip_polyline_polygon(&[[-5.0, 5.0], [15.0, 5.0]], &bounds, false);
        assert_eq!(clipped, vec![vec![[0.0, 5.0], [10.0, 5.0]]]);
        let loop_points = clip_loop_polygon(
            &[[-5.0, -5.0], [15.0, -5.0], [15.0, 15.0], [-5.0, 15.0]],
            &bounds,
        );
        assert!(loop_points.len() >= 3);
        assert!(loop_points.iter().all(|p| p[0] >= 0.0 && p[0] <= 10.0));
        assert!(loop_points.iter().all(|p| p[1] >= 0.0 && p[1] <= 10.0));
        let u_shape = [
            [0.0, 0.0],
            [3.0, 0.0],
            [3.0, 3.0],
            [2.0, 3.0],
            [2.0, 1.0],
            [1.0, 1.0],
            [1.0, 3.0],
            [0.0, 3.0],
        ];
        let paths = clip_polyline_polygon(&[[-1.0, 2.0], [4.0, 2.0]], &u_shape, false);
        assert_eq!(paths.len(), 2, "{paths:?}");
    }

    fn line_entity() -> SceneEntity {
        SceneEntity {
            handle: "line".into(),
            kind: "LINE".into(),
            layer: "0".into(),
            color: "#ffffff".into(),
            draw_order: 0,
            viewport_id: None,
            model_units_per_paper: None,
            clip: None,
            visible: true,
            aci: None,
            font: None,
            space: "model".into(),
            layout: "Model".into(),
            block_path: vec![],
            bbox: Some(vec![0.0, 0.0, 0.0, 1.0, 1.0, 0.0]),
            lineweight: None,
            line_type: None,
            underlay: None,
            fill_pattern: None,
            fill_gradient: None,
            fill_loops: None,
            hatch_loops: None,
            text_paths: None,
            geometry: SceneGeometry {
                kind: "line".into(),
                points: Some(vec![[0.0, 0.0], [1.0, 1.0]]),
                closed: Some(false),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            },
            text_layout: None,
        }
    }

    #[test]
    fn hatch_polyline_bulge_is_sampled() {
        let polyline = PolylineEdge {
            vertices: vec![Vector3::new(0.0, 0.0, 1.0), Vector3::new(10.0, 0.0, 0.0)],
            is_closed: false,
        };
        let mut points = Vec::new();
        append_bulge_polyline(&mut points, &polyline);
        assert!(points.len() > 3);
        // Positive bulge is CCW: with Y up the arc is below the chord.
        assert!(points.iter().any(|point| point[1] < -0.5));
        assert_eq!(points.first(), Some(&[0.0, 0.0]));
        assert_eq!(points.last(), Some(&[10.0, 0.0]));
    }

    #[test]
    fn sanitize_rejects_empty_and_non_finite_geometry() {
        let mut entity = line_entity();
        entity.bbox = Some(vec![f64::NAN, 0.0, 0.0, 1.0, 1.0, 0.0]);
        assert!(sanitize_entity(&mut entity));
        assert!(entity.bbox.is_none());

        entity.geometry.points = Some(vec![[0.0, 0.0]]);
        assert!(!sanitize_entity(&mut entity));

        entity.geometry.points = Some(vec![[0.0, 0.0], [f64::INFINITY, 1.0]]);
        assert!(!sanitize_entity(&mut entity));

        entity.geometry.points = Some(vec![[0.0, 0.0], [1.0, 1.0]]);
        entity.bbox = Some(vec![10.0, 0.0, 0.0, 0.0, 10.0, 0.0]);
        assert!(sanitize_entity(&mut entity));
        assert!(entity.bbox.is_none());

        entity.bbox = Some(vec![0.0, 0.0, 0.0, 1.0, 1.0, 0.0]);
        assert!(sanitize_entity(&mut entity));
        assert!(entity.bbox.is_some());
    }

    #[test]
    fn table_merged_cell_spans_columns() {
        let mut table = Table::new(Vector3::new(0.0, 0.0, 0.0), 2, 2);
        table.rows[0].height = 5.0;
        table.rows[1].height = 5.0;
        table.columns[0].width = 10.0;
        table.columns[1].width = 10.0;
        table.rows[0].cells[0].merge_width = 2;
        table
            .merged_ranges
            .push(acadrust::entities::CellRange::new(0, 0, 0, 1));
        let mut out = Vec::new();
        let doc = acadrust::CadDocument::new();
        table::collect_table(
            &doc,
            &table,
            "paper",
            "Layout1",
            &[],
            0,
            std::path::Path::new(""),
            &mut out,
        );
        let rects: Vec<_> = out.iter().filter(|entity| entity.kind == "TABLE").collect();
        assert_eq!(rects.len(), 3);
        assert!(rects.iter().any(|entity| {
            let points = entity.geometry.points.as_ref().unwrap();
            (points[1][0] - points[0][0]).abs() >= 19.9
        }));
    }

    #[test]
    fn table_cells_emit_borders_and_text() {
        let mut table = Table::new(Vector3::new(10.0, 20.0, 0.0), 2, 2);
        table.rows[0].height = 5.0;
        table.rows[1].height = 5.0;
        table.columns[0].width = 20.0;
        table.columns[1].width = 20.0;
        table.rows[0].cells[0] = acadrust::entities::TableCell::text("HEADER");
        let mut out = Vec::new();
        let doc = acadrust::CadDocument::new();
        table::collect_table(
            &doc,
            &table,
            "paper",
            "Layout1",
            &[],
            0,
            std::path::Path::new(""),
            &mut out,
        );
        assert!(out.len() >= 5);
        assert!(out.iter().any(
            |entity| entity.kind == "TEXT" && entity.geometry.text.as_deref() == Some("HEADER")
        ));
        assert!(out
            .iter()
            .any(|entity| entity.kind == "TABLE" && entity.geometry.kind == "rect"));
    }
    #[test]
    fn dimension_without_block_is_exploded_to_text_and_lines() {
        use acadrust::entities::{Dimension, DimensionLinear};
        let mut doc = acadrust::CadDocument::new();
        let dimension = DimensionLinear::horizontal(
            Vector3::new(0.0, 0.0, 0.0),
            Vector3::new(9000.0, 0.0, 0.0),
        );
        let entity = EntityType::Dimension(Box::new(Dimension::Linear(dimension)));
        let mut out = Vec::new();
        collect(
            &doc,
            &entity,
            "model",
            "Model",
            &[],
            0,
            &mut out,
            std::path::Path::new(""),
        );
        let _ = &mut doc;
        assert!(out.iter().any(|item| item.geometry.kind == "text"));
        assert!(out.iter().any(|item| item.geometry.kind == "line"));
    }

    #[test]
    fn dimension_ticks_are_emitted_for_architectural_style() {
        use acadrust::entities::{Dimension, DimensionLinear};
        let mut doc = acadrust::CadDocument::new();
        let mut style = acadrust::DimStyle::standard();
        style.name = "ARCH".into();
        style.dimtsz = 25.0;
        style.dimscale = 1.0;
        doc.dim_styles.add(style).expect("dim style");
        let mut dimension = DimensionLinear::horizontal(
            Vector3::new(0.0, 0.0, 0.0),
            Vector3::new(9000.0, 0.0, 0.0),
        );
        dimension.base.style_name = "ARCH".into();
        let entity = EntityType::Dimension(Box::new(Dimension::Linear(dimension)));
        let mut out = Vec::new();
        collect(
            &doc,
            &entity,
            "model",
            "Model",
            &[],
            0,
            &mut out,
            std::path::Path::new(""),
        );
        assert!(
            out.iter()
                .filter(|item| item.geometry.kind == "line")
                .count()
                >= 5
        );
    }
}
