use std::collections::HashSet;
use std::path::Path;

use super::{color_hex, font_for_style, SceneClip, SceneEntity, SceneGeometry, SceneTextLayout};

pub(super) fn collect_table(
    doc: &acadrust::CadDocument,
    table: &acadrust::entities::Table,
    space: &str,
    layout: &str,
    block_path: &[String],
    depth: usize,
    host_path: &Path,
    out: &mut Vec<SceneEntity>,
) {
    if table.rows.is_empty() || table.columns.is_empty() {
        return;
    }
    let origin = table.insertion_point;
    let direction = if table
        .horizontal_direction
        .x
        .hypot(table.horizontal_direction.y)
        > 1e-12
    {
        table.horizontal_direction.normalize()
    } else {
        acadrust::types::Vector3::new(1.0, 0.0, 0.0)
    };
    let normal = acadrust::types::Vector3::new(-direction.y, direction.x, 0.0);
    let table_handle = format!("{:?}", table.common.handle);
    let color = color_hex(doc, &table.common.layer, table.common.color);
    let visible = !table.common.invisible
        && doc
            .layers
            .get(&table.common.layer)
            .map(|layer| !layer.flags.off && !layer.flags.frozen)
            .unwrap_or(true);
    let column_widths: Vec<f64> = table
        .columns
        .iter()
        .map(|column| {
            if column.width.is_finite() && column.width > 0.0 {
                column.width
            } else {
                0.0
            }
        })
        .collect();
    let row_heights: Vec<f64> = table
        .rows
        .iter()
        .map(|row| {
            if row.height.is_finite() && row.height > 0.0 {
                row.height
            } else {
                0.0
            }
        })
        .collect();
    let table_font_style = table
        .base_style
        .as_ref()
        .map(|value| value.text_style_name.clone())
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| "Standard".to_string());
    let mut covered: HashSet<(usize, usize)> = HashSet::new();
    for range in &table.merged_ranges {
        for row in range.top_row..=range.bottom_row.min(table.rows.len().saturating_sub(1)) {
            for column in
                range.left_col..=range.right_col.min(table.columns.len().saturating_sub(1))
            {
                if row != range.top_row || column != range.left_col {
                    covered.insert((row, column));
                }
            }
        }
    }
    let mut y = 0.0;
    for (row_index, row) in table.rows.iter().enumerate() {
        let height = row_heights[row_index];
        let mut x = 0.0;
        for (col_index, _column) in table.columns.iter().enumerate() {
            let width = column_widths[col_index];
            if covered.contains(&(row_index, col_index)) {
                x += width;
                continue;
            }
            let cell_ref = row.cells.get(col_index);
            let span_columns = cell_ref
                .map(|cell| cell.merge_width.max(1) as usize)
                .unwrap_or(1)
                .min(table.columns.len().saturating_sub(col_index));
            let span_rows = cell_ref
                .map(|cell| cell.merge_height.max(1) as usize)
                .unwrap_or(1)
                .min(table.rows.len().saturating_sub(row_index));
            let span_width: f64 = column_widths[col_index..col_index + span_columns]
                .iter()
                .sum();
            let span_height: f64 = row_heights[row_index..row_index + span_rows].iter().sum();
            let p0 = origin + direction * x + normal * (-y);
            let p1 = origin + direction * (x + span_width) + normal * (-(y + span_height));
            let x0 = p0.x.min(p1.x);
            let x1 = p0.x.max(p1.x);
            let y0 = p0.y.min(p1.y);
            let y1 = p0.y.max(p1.y);
            let bbox = vec![x0, y0, 0.0, x1, y1, 0.0];
            let handle = format!("{table_handle}:{row_index}:{col_index}");
            let base = SceneEntity {
                handle: handle.clone(),
                kind: "TABLE".into(),
                layer: table.common.layer.clone(),
                color: color.to_string(),
                draw_order: 0,
                viewport_id: None,
                model_units_per_paper: None,
                clip: None,
                visible,
                aci: None,
                font: font_for_style(doc, &table_font_style),
                space: space.to_string(),
                layout: layout.to_string(),
                block_path: block_path.to_vec(),
                bbox: Some(bbox.clone()),
                lineweight: table.common.line_weight.millimeters(),
                line_type: None,
                underlay: None,
                fill_pattern: None,
                fill_gradient: None,
                fill_loops: None,
                hatch_loops: None,
                text_paths: None,
                geometry: SceneGeometry {
                    kind: "rect".into(),
                    points: Some(vec![[x0, y0], [x1, y1]]),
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
            };
            out.push(base);
            if let Some(cell) = cell_ref {
                if cell.cell_type == acadrust::entities::CellType::Block {
                    for content in &cell.contents {
                        if let Some(handle) = content.block_handle {
                            let Some(record) = doc.block_records.iter().find(|record| record.handle == handle) else {
                                continue;
                            };
                            let block_entities: Vec<acadrust::EntityType> =
                                doc.entities_in_block(&record.name).cloned().collect();
                            if block_entities.is_empty() {
                                continue;
                            }
                            let mut insert = acadrust::entities::Insert::new(
                                record.name.clone(),
                                acadrust::types::Vector3::new(
                                    (x0 + x1) / 2.0,
                                    (y0 + y1) / 2.0,
                                    origin.z,
                                ),
                            );
                            let scale = if content.scale.is_finite() && content.scale.abs() > 1e-12 {
                                content.scale.abs()
                            } else {
                                1.0
                            };
                            insert.set_x_scale(scale);
                            insert.set_y_scale(scale);
                            insert.rotation = content.rotation;
                            let mut path = block_path.to_vec();
                            path.push(record.name.clone());
                            let mut block_out = Vec::new();
                            for child in insert.explode(&block_entities) {
                                super::collect(
                                    doc,
                                    &child,
                                    space,
                                    layout,
                                    &path,
                                    depth + 1,
                                    &mut block_out,
                                    host_path,
                                );
                            }
                            if block_out.is_empty() {
                                continue;
                            }
                            let has_pic = block_out.iter().any(|item| item.layer == "PIC");
                            if has_pic {
                                block_out.retain(|item| item.layer == "PIC");
                            }
                            if has_pic && !block_out.is_empty() {
                                let mut bx0 = f64::INFINITY;
                                let mut by0 = f64::INFINITY;
                                let mut bx1 = f64::NEG_INFINITY;
                                let mut by1 = f64::NEG_INFINITY;
                                for item in &block_out {
                                    if let Some(bb) = &item.bbox {
                                        if bb.len() == 6 && bb.iter().all(|v| v.is_finite()) {
                                            bx0 = bx0.min(bb[0]);
                                            by0 = by0.min(bb[1]);
                                            bx1 = bx1.max(bb[3]);
                                            by1 = by1.max(bb[4]);
                                        }
                                    }
                                }
                                if bx1 > bx0 && by1 > by0 {
                                    let geom = content.geometry.as_ref();
                                    let tw = geom
                                        .map(|value| value.width)
                                        .filter(|value| value.is_finite() && *value > 0.0)
                                        .unwrap_or(x1 - x0);
                                    let th = geom
                                        .map(|value| value.height)
                                        .filter(|value| value.is_finite() && *value > 0.0)
                                        .unwrap_or(y1 - y0);
                                    let sx = tw / (bx1 - bx0);
                                    let sy = th / (by1 - by0);
                                    let cx = (x0 + x1) / 2.0;
                                    let cy = (y0 + y1) / 2.0;
                                    let scx = (bx0 + bx1) / 2.0;
                                    let scy = (by0 + by1) / 2.0;
                                    for item in &mut block_out {
                                        if let Some(points) = &mut item.geometry.points {
                                            for point in points.iter_mut() {
                                                point[0] = cx + (point[0] - scx) * sx;
                                                point[1] = cy + (point[1] - scy) * sy;
                                            }
                                        }
                                        if let Some(anchor) = &mut item.geometry.anchor {
                                            anchor[0] = cx + (anchor[0] - scx) * sx;
                                            anchor[1] = cy + (anchor[1] - scy) * sy;
                                        }
                                        if let Some(center) = &mut item.geometry.center {
                                            center[0] = cx + (center[0] - scx) * sx;
                                            center[1] = cy + (center[1] - scy) * sy;
                                        }
                                        if let Some(radius) = &mut item.geometry.radius {
                                            *radius *= (sx.abs() + sy.abs()) / 2.0;
                                        }
                                        if let Some(height) = &mut item.geometry.height {
                                            *height *= sy.abs();
                                        }
                                    }
                                }
                            }
                            let cell_clip = SceneClip {
                                points: vec![
                                    [x0, y0],
                                    [x1, y0],
                                    [x1, y1],
                                    [x0, y1],
                                ],
                            };
                            for item in &mut block_out {
                                item.color = "#1f2937".to_string();
                                item.aci = None;
                                item.lineweight = Some(0.1);
                                item.clip = Some(cell_clip.clone());
                                item.bbox = Some(vec![x0, y0, 0.0, x1, y1, 0.0]);
                            }
                            out.extend(block_out);
                        }
                    }
                    x += width;
                    continue;
                }
                let text = {
                    cell.contents
                        .iter()
                        .map(|content| {
                            if !content.value.text.is_empty() {
                                crate::normalize_mtext(&content.value.text)
                            } else {
                                crate::normalize_mtext(&content.value.formatted_value)
                            }
                        })
                        .filter(|value| !value.is_empty())
                        .collect::<Vec<_>>()
                        .join("\n")
                };
                if !text.is_empty() {
                    let text_style = cell
                        .contents
                        .iter()
                        .map(|value| value.text_style_name.clone())
                        .find(|value| !value.is_empty())
                        .or_else(|| {
                            cell.style
                                .as_ref()
                                .map(|value| value.text_style_name.clone())
                        })
                        .or_else(|| {
                            table
                                .base_style
                                .as_ref()
                                .map(|value| value.text_style_name.clone())
                        })
                        .filter(|value| !value.is_empty())
                        .unwrap_or_else(|| "Standard".to_string());
                    let text_rotation = direction.y.atan2(direction.x)
                        + cell
                            .contents
                            .first()
                            .map(|content| content.rotation)
                            .unwrap_or(0.0);
                    let text_height = cell
                        .contents
                        .iter()
                        .map(|content| content.text_height)
                        .find(|value| value.is_finite() && *value > 0.0)
                        .unwrap_or((span_height * 0.6).max(0.1));
                    let _geometry = cell
                        .contents
                        .first()
                        .and_then(|value| value.geometry.as_ref());
                    let _attach = cell
                        .contents
                        .iter()
                        .find_map(|content| {
                            (1..=9)
                                .contains(&content.alignment)
                                .then_some(content.alignment as u8)
                        })
                        .unwrap_or(1);
                    let margin = (span_height * 0.08).min(span_width * 0.08);
                    let anchor =
                        acadrust::types::Vector3::new((x0 + x1) / 2.0, (y0 + y1) / 2.0, origin.z);
                    let text_width = (span_width - 2.0 * margin).max(0.0);
                    let anchor_attach = 5u8;
                    out.push(SceneEntity {
                        handle: format!("{handle}:text"),
                        kind: "TEXT".into(),
                        layer: table.common.layer.clone(),
                        color: color.to_string(),
                        draw_order: 0,
                        viewport_id: None,
                        model_units_per_paper: None,
                        clip: None,
                        visible,
                        aci: None,
                        font: font_for_style(doc, &text_style),
                        space: space.to_string(),
                        layout: layout.to_string(),
                        block_path: block_path.to_vec(),
                        bbox: Some(bbox),
                        lineweight: None,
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
                            text: Some(text),
                            anchor: Some([anchor.x, anchor.y]),
                            height: Some(text_height),
                            rotation: Some(text_rotation),
                            image_ref: None,
                        },
                        text_layout: Some(SceneTextLayout {
                            halign: "Center".into(),
                            valign: "Middle".into(),
                            attach: Some(anchor_attach),
                            width: Some(text_width),
                            line_spacing: Some(1.0),
                            width_factor: 1.0,
                            oblique: 0.0,
                            style: String::new(),
                            generation: 0,
                        }),
                    });
                }
            }
            x += width;
        }
        y += height;
    }
}

#[cfg(test)]
mod block_cell_tests {
    use super::*;
    use acadrust::entities::{CellContentGeometry, EntityType, Line, Table, TableCell};
    use acadrust::tables::BlockRecord;
    use acadrust::types::{DxfVersion, Vector3};
    use acadrust::CadDocument;

    #[test]
    fn block_cell_emits_geometry_not_placeholder() {
        let mut doc = CadDocument::with_version(DxfVersion::AC1032);
        let mut block = BlockRecord::new("symbol");
        block.handle = doc.allocate_handle();
        block.block_entity_handle = doc.allocate_handle();
        block.block_end_handle = doc.allocate_handle();
        let block_handle = block.handle;
        doc.block_records.add(block).unwrap();
        let mut line = Line::from_points(
            Vector3::new(0.0, 0.0, 0.0),
            Vector3::new(10.0, 10.0, 0.0),
        );
        line.common.owner_handle = block_handle;
        doc.add_entity(EntityType::Line(line)).unwrap();

        let mut table = Table::new(Vector3::ZERO, 1, 1);
        table.rows[0].height = 10.0;
        table.columns[0].width = 10.0;
        table.rows[0].cells[0] = TableCell::block(block_handle);
        if let Some(content) = table.rows[0].cells[0].contents.first_mut() {
            content.geometry = Some(CellContentGeometry {
                distance_to_top_left: Vector3::ZERO,
                distance_to_center: Vector3::ZERO,
                width: 8.0,
                height: 8.0,
                outer_width: 8.0,
                outer_height: 8.0,
                flags: 0,
            });
        }
        let mut out = Vec::new();
        collect_table(
            &doc,
            &table,
            "paper",
            "Layout1",
            &[],
            0,
            std::path::Path::new(""),
            &mut out,
        );
        assert!(out.iter().any(|entity| entity.kind == "LINE"));
        assert!(!out.iter().any(|entity| {
            entity.kind == "TEXT" && entity.geometry.text.as_deref() == Some("[BLOCK]")
        }));
    }

    #[test]
    fn block_cell_prefers_pic_schematic_geometry() {
        let mut doc = CadDocument::with_version(DxfVersion::AC1032);
        let mut block = BlockRecord::new("section");
        block.handle = doc.allocate_handle();
        block.block_entity_handle = doc.allocate_handle();
        block.block_end_handle = doc.allocate_handle();
        let block_handle = block.handle;
        doc.block_records.add(block).unwrap();
        let mut pic = Line::from_points(
            Vector3::new(0.0, 0.0, 0.0),
            Vector3::new(10.0, 10.0, 0.0),
        );
        pic.common.owner_handle = block_handle;
        pic.common.layer = "PIC".to_string();
        doc.add_entity(EntityType::Line(pic)).unwrap();
        let mut dim = Line::from_points(
            Vector3::new(0.0, 0.0, 0.0),
            Vector3::new(20.0, 20.0, 0.0),
        );
        dim.common.owner_handle = block_handle;
        dim.common.layer = "_0.13_РАЗМЕРЫ".to_string();
        doc.add_entity(EntityType::Line(dim)).unwrap();

        let mut table = Table::new(Vector3::ZERO, 1, 1);
        table.rows[0].height = 10.0;
        table.columns[0].width = 10.0;
        table.rows[0].cells[0] = TableCell::block(block_handle);
        if let Some(content) = table.rows[0].cells[0].contents.first_mut() {
            content.geometry = Some(CellContentGeometry {
                distance_to_top_left: Vector3::ZERO,
                distance_to_center: Vector3::ZERO,
                width: 8.0,
                height: 8.0,
                outer_width: 8.0,
                outer_height: 8.0,
                flags: 0,
            });
        }
        let mut out = Vec::new();
        collect_table(
            &doc,
            &table,
            "paper",
            "Layout1",
            &[],
            0,
            std::path::Path::new(""),
            &mut out,
        );
        let lines: Vec<_> = out.iter().filter(|entity| entity.kind == "LINE").collect();
        assert_eq!(lines.len(), 1);
        assert_eq!(lines[0].layer, "PIC");
        assert_eq!(lines[0].color, "#1f2937");
    }
}
