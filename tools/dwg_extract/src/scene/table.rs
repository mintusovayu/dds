use std::collections::HashSet;

use super::{color_hex, SceneEntity, SceneGeometry, SceneTextLayout};

pub(super) fn collect_table(
    doc: &acadrust::CadDocument,
    table: &acadrust::entities::Table,
    space: &str,
    layout: &str,
    block_path: &[String],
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
                font: None,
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
                },
                text_layout: None,
            };
            out.push(base);
            if let Some(cell) = cell_ref {
                let text = if cell.cell_type == acadrust::entities::CellType::Block {
                    cell.contents
                        .iter()
                        .map(|content| content.value.formatted_value.clone())
                        .find(|value| !value.is_empty())
                        .unwrap_or_else(|| "[BLOCK]".to_string())
                } else {
                    cell.contents
                        .iter()
                        .map(|content| {
                            if !content.value.text.is_empty() {
                                content.value.text.clone()
                            } else {
                                content.value.formatted_value.clone()
                            }
                        })
                        .filter(|value| !value.is_empty())
                        .collect::<Vec<_>>()
                        .join("\n")
                };
                if !text.is_empty() {
                    let text_height = cell
                        .contents
                        .iter()
                        .map(|content| content.text_height)
                        .find(|value| value.is_finite() && *value > 0.0)
                        .unwrap_or((span_height * 0.6).max(0.1));
                    let attach = cell
                        .contents
                        .iter()
                        .find_map(|content| {
                            (1..=9)
                                .contains(&content.alignment)
                                .then_some(content.alignment as u8)
                        })
                        .unwrap_or(1);
                    let margin = (span_height * 0.08).min(span_width * 0.08);
                    let anchor = origin + direction * (x + margin) + normal * (-(y + margin));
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
                        font: None,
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
                            rotation: Some(direction.y.atan2(direction.x)),
                        },
                        text_layout: Some(SceneTextLayout {
                            halign: String::new(),
                            valign: String::new(),
                            attach: Some(attach),
                            width: Some((span_width - 2.0 * margin).max(0.0)),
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
