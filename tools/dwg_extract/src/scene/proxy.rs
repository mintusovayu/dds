use acadrust::entities::proxy_graphics::{
    CheckedProxyGraphicRecord, CheckedProxyGraphics, ProxyGraphicCommand,
};

use super::{bbox_of_points, color_hex, SceneEntity, SceneGeometry};

pub(super) fn collect_proxy(
    common: &acadrust::entities::EntityCommon,
    data: &[u8],
    space: &str,
    layout: &str,
    block_path: &[String],
    out: &mut Vec<SceneEntity>,
) {
    let Ok(graphics) = CheckedProxyGraphics::decode_checked(data) else {
        return;
    };
    let mut transform = [
        1.0f64, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0,
    ];
    let mut stack: Vec<[f64; 16]> = Vec::new();
    let mut color = color_hex(&acadrust::CadDocument::new(), &common.layer, common.color);
    let mut lineweight = common.line_weight.millimeters();
    let mut fill_mode = false;
    let mut index = 0usize;
    let apply = |x: f64, y: f64, matrix: &[f64; 16]| -> [f64; 2] {
        [
            matrix[0] * x + matrix[1] * y + matrix[3],
            matrix[4] * x + matrix[5] * y + matrix[7],
        ]
    };
    let mut push = |geometry: SceneGeometry,
                    bbox: Option<Vec<f64>>,
                    kind: &str,
                    color: &str,
                    lineweight: Option<f64>| {
        let handle = format!("{:?}:proxy:{index}", common.handle);
        index += 1;
        out.push(SceneEntity {
            handle,
            kind: kind.to_string(),
            layer: common.layer.clone(),
            color: color.to_string(),
            draw_order: 0,
            viewport_id: None,
            model_units_per_paper: None,
            clip: None,
            visible: true,
            aci: None,
            font: None,
            space: space.to_string(),
            layout: layout.to_string(),
            block_path: block_path.to_vec(),
            bbox,
            lineweight,
            line_type: None,
            underlay: None,
            fill_pattern: None,
            fill_gradient: None,
            fill_loops: None,
            hatch_loops: None,
            text_paths: None,
            geometry,
            text_layout: None,
        });
    };
    for record in graphics.records {
        let CheckedProxyGraphicRecord::Command(command) = record else {
            continue;
        };
        match command {
            ProxyGraphicCommand::PushTransform(matrix) => {
                stack.push(transform);
                transform = matrix;
            }
            ProxyGraphicCommand::PopTransform => {
                if let Some(previous) = stack.pop() {
                    transform = previous;
                }
            }
            ProxyGraphicCommand::ColorIndex(value) => {
                color = acadrust::types::Color::from_index(value.min(255) as i16)
                    .rgb()
                    .map(|(r, g, b)| format!("#{r:02x}{g:02x}{b:02x}"))
                    .unwrap_or(color.clone());
            }
            ProxyGraphicCommand::LineWeight(value) => lineweight = Some(value as f64 / 100.0),
            ProxyGraphicCommand::Fill(value) => fill_mode = value,
            ProxyGraphicCommand::Circle { center, radius, .. } => {
                let c = apply(center.x, center.y, &transform);
                if radius.is_finite() && radius > 0.0 {
                    push(
                        SceneGeometry {
                            kind: "circle".into(),
                            points: None,
                            closed: Some(true),
                            center: Some(c),
                            radius: Some(radius),
                            start_angle: None,
                            end_angle: None,
                            text: None,
                            anchor: None,
                            height: None,
                            rotation: None,
                            image_ref: None,
                        },
                        Some(vec![
                            c[0] - radius,
                            c[1] - radius,
                            0.0,
                            c[0] + radius,
                            c[1] + radius,
                            0.0,
                        ]),
                        "PROXY_CIRCLE",
                        &color,
                        lineweight,
                    );
                }
            }
            ProxyGraphicCommand::CircularArc {
                center,
                radius,
                start_direction,
                sweep_angle,
                ..
            } => {
                let c = apply(center.x, center.y, &transform);
                let start = start_direction.y.atan2(start_direction.x);
                let end = start + sweep_angle;
                if radius.is_finite() && radius > 0.0 && start.is_finite() && end.is_finite() {
                    push(
                        SceneGeometry {
                            kind: "arc".into(),
                            points: None,
                            closed: None,
                            center: Some(c),
                            radius: Some(radius),
                            start_angle: Some(start),
                            end_angle: Some(end),
                            text: None,
                            anchor: None,
                            height: None,
                            rotation: None,
                            image_ref: None,
                        },
                        Some(vec![
                            c[0] - radius,
                            c[1] - radius,
                            0.0,
                            c[0] + radius,
                            c[1] + radius,
                            0.0,
                        ]),
                        "PROXY_ARC",
                        &color,
                        lineweight,
                    );
                }
            }
            ProxyGraphicCommand::Polyline(points) => {
                let converted: Vec<[f64; 2]> =
                    points.iter().map(|p| apply(p.x, p.y, &transform)).collect();
                if converted.len() >= 2 {
                    let bbox = bbox_of_points(&converted);
                    push(
                        SceneGeometry {
                            kind: "polyline".into(),
                            points: Some(converted),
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
                        Some(bbox),
                        "PROXY_POLYLINE",
                        &color,
                        lineweight,
                    );
                }
            }
            ProxyGraphicCommand::Polygon(points) => {
                let converted: Vec<[f64; 2]> =
                    points.iter().map(|p| apply(p.x, p.y, &transform)).collect();
                if converted.len() >= 2 {
                    let bbox = bbox_of_points(&converted);
                    if fill_mode {
                        push(
                            SceneGeometry {
                                kind: "fill".into(),
                                points: Some(converted.clone()),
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
                            Some(bbox),
                            "PROXY_FILL",
                            &color,
                            lineweight,
                        );
                    } else {
                        push(
                            SceneGeometry {
                                kind: "polyline".into(),
                                points: Some(converted),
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
                            Some(bbox),
                            "PROXY_POLYLINE",
                            &color,
                            lineweight,
                        );
                    }
                }
            }
            ProxyGraphicCommand::PolylineWithNormal { vertices, .. } => {
                let converted: Vec<[f64; 2]> = vertices
                    .iter()
                    .map(|p| apply(p.x, p.y, &transform))
                    .collect();
                if converted.len() >= 2 {
                    let bbox = bbox_of_points(&converted);
                    push(
                        SceneGeometry {
                            kind: "polyline".into(),
                            points: Some(converted),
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
                        Some(bbox),
                        "PROXY_POLYLINE",
                        &color,
                        lineweight,
                    );
                }
            }
            ProxyGraphicCommand::StyledUnicodeText(text) => {
                let point = apply(text.position.x, text.position.y, &transform);
                let rotation = text.direction.y.atan2(text.direction.x);
                push(
                    SceneGeometry {
                        kind: "text".into(),
                        points: None,
                        closed: None,
                        center: None,
                        radius: None,
                        start_angle: None,
                        end_angle: None,
                        text: Some(text.text.clone()),
                        anchor: Some(point),
                        height: Some(text.height),
                        rotation: Some(rotation),
                        image_ref: None,
                    },
                    Some(vec![point[0], point[1], 0.0, point[0], point[1], 0.0]),
                    "PROXY_TEXT",
                    &color,
                    lineweight,
                );
            }
            ProxyGraphicCommand::LegacyText(text) => {
                let point = apply(text.position.x, text.position.y, &transform);
                let rotation = text.direction.y.atan2(text.direction.x);
                let value = String::from_utf8_lossy(&text.text).to_string();
                push(
                    SceneGeometry {
                        kind: "text".into(),
                        points: None,
                        closed: None,
                        center: None,
                        radius: None,
                        start_angle: None,
                        end_angle: None,
                        text: Some(value),
                        anchor: Some(point),
                        height: Some(text.height),
                        rotation: Some(rotation),
                        image_ref: None,
                    },
                    Some(vec![point[0], point[1], 0.0, point[0], point[1], 0.0]),
                    "PROXY_TEXT",
                    &color,
                    lineweight,
                );
            }
            _ => {}
        }
    }
}
