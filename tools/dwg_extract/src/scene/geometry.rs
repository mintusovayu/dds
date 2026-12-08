use acadrust::entities::hatch::{CircularArcEdge, EllipticArcEdge, PolylineEdge, SplineEdge};
use acadrust::EntityType;

use super::{bbox, point2, SceneFillPattern, SceneGeometry, SceneGradient, ScenePatternLine};

fn normalize_arc_angles(start: f64, end: f64, counter_clockwise: bool) -> Option<(f64, f64)> {
    if !start.is_finite() || !end.is_finite() {
        return None;
    }
    let mut start = start.rem_euclid(std::f64::consts::TAU);
    let mut end = end.rem_euclid(std::f64::consts::TAU);
    if counter_clockwise {
        if end <= start {
            end += std::f64::consts::TAU;
        }
    } else if start <= end {
        start += std::f64::consts::TAU;
    }
    let span = end - start;
    // Clockwise arcs are represented by a negative span. The previous
    // check rejected them, after which hatch fallback drew a full circle
    // and produced self-intersecting fills.
    if !span.is_finite() || span.abs() > std::f64::consts::TAU + 1e-6 {
        return None;
    }
    Some((start, end))
}

fn append_sampled(target: &mut Vec<[f64; 2]>, source: impl IntoIterator<Item = [f64; 2]>) {
    for point in source {
        if target.last() != Some(&point) {
            target.push(point);
        }
    }
}

fn append_circular_arc(target: &mut Vec<[f64; 2]>, arc: &CircularArcEdge) {
    let Some((start, end)) =
        normalize_arc_angles(arc.start_angle, arc.end_angle, arc.counter_clockwise)
    else {
        return;
    };
    let steps = 32;
    let points = (0..=steps).map(|step| {
        let t = start + (end - start) * (step as f64 / steps as f64);
        [
            arc.center.x + arc.radius * t.cos(),
            arc.center.y + arc.radius * t.sin(),
        ]
    });
    append_sampled(target, points);
}

fn append_elliptic_arc(target: &mut Vec<[f64; 2]>, arc: &EllipticArcEdge) {
    let Some((start, end)) =
        normalize_arc_angles(arc.start_angle, arc.end_angle, arc.counter_clockwise)
    else {
        return;
    };
    let major = arc.major_axis_endpoint;
    let minor = [
        -major.y * arc.minor_axis_ratio,
        major.x * arc.minor_axis_ratio,
    ];
    let steps = 32;
    let points = (0..=steps).map(|step| {
        let t = start + (end - start) * (step as f64 / steps as f64);
        let (sin, cos) = t.sin_cos();
        [
            arc.center.x + major.x * cos + minor[0] * sin,
            arc.center.y + major.y * cos + minor[1] * sin,
        ]
    });
    append_sampled(target, points);
}

pub(super) fn append_bulges(
    target: &mut Vec<[f64; 2]>,
    vertices: &[[f64; 2]],
    bulges: &[f64],
    closed: bool,
) {
    if vertices.len() < 2 {
        return;
    }
    let last = if closed {
        vertices.len()
    } else {
        vertices.len() - 1
    };
    for index in 0..last {
        let p0 = vertices[index];
        let p1 = vertices[(index + 1) % vertices.len()];
        let dx = p1[0] - p0[0];
        let dy = p1[1] - p0[1];
        let chord = dx.hypot(dy);
        let bulge = bulges.get(index).copied().unwrap_or(0.0);
        if chord < 1e-12 || !bulge.is_finite() || bulge.abs() < 1e-12 {
            append_sampled(target, [p0, p1]);
            continue;
        }
        // Positive bulge is counter-clockwise; for a directed chord in
        // standard XY that arc lies to the RIGHT of the chord.
        let normal = [dy / chord, -dx / chord];
        let sagitta = bulge * chord * 0.5;
        let control = [
            (p0[0] + p1[0]) * 0.5 + normal[0] * sagitta * 2.0,
            (p0[1] + p1[1]) * 0.5 + normal[1] * sagitta * 2.0,
        ];
        let steps = 20;
        let points = (0..=steps).map(|step| {
            let t = step as f64 / steps as f64;
            let one_minus = 1.0 - t;
            [
                one_minus * one_minus * p0[0] + 2.0 * one_minus * t * control[0] + t * t * p1[0],
                one_minus * one_minus * p0[1] + 2.0 * one_minus * t * control[1] + t * t * p1[1],
            ]
        });
        append_sampled(target, points);
    }
}

pub(super) fn append_bulge_polyline(target: &mut Vec<[f64; 2]>, polyline: &PolylineEdge) {
    if polyline.vertices.len() < 2 {
        return;
    }
    let last = if polyline.is_closed {
        polyline.vertices.len()
    } else {
        polyline.vertices.len() - 1
    };
    for index in 0..last {
        let p0 = polyline.vertices[index];
        let p1 = polyline.vertices[(index + 1) % polyline.vertices.len()];
        let dx = p1.x - p0.x;
        let dy = p1.y - p0.y;
        let chord = dx.hypot(dy);
        let bulge = p0.z;
        if chord < 1e-12 || bulge.abs() < 1e-12 {
            append_sampled(target, [[p0.x, p0.y], [p1.x, p1.y]]);
            continue;
        }
        // Positive bulge is counter-clockwise; for a directed chord in
        // standard XY that arc lies to the RIGHT of the chord.
        let normal = [dy / chord, -dx / chord];
        let sagitta = bulge * chord * 0.5;
        let control = [
            (p0.x + p1.x) * 0.5 + normal[0] * sagitta * 2.0,
            (p0.y + p1.y) * 0.5 + normal[1] * sagitta * 2.0,
        ];
        let steps = 20;
        let points = (0..=steps).map(|step| {
            let t = step as f64 / steps as f64;
            let one_minus = 1.0 - t;
            [
                one_minus * one_minus * p0.x + 2.0 * one_minus * t * control[0] + t * t * p1.x,
                one_minus * one_minus * p0.y + 2.0 * one_minus * t * control[1] + t * t * p1.y,
            ]
        });
        append_sampled(target, points);
    }
}

fn append_spline_edge(target: &mut Vec<[f64; 2]>, edge: &SplineEdge) {
    let control: Vec<[f64; 2]> = edge
        .control_points
        .iter()
        .map(|point| [point.x, point.y])
        .collect();
    let degree = edge.degree.max(0) as usize;
    if control.len() >= 2 && degree > 0 && edge.knots.len() >= control.len() + degree + 1 {
        let weights: Vec<f64> = if edge.rational && edge.control_points.len() == control.len() {
            edge.control_points.iter().map(|point| point.z).collect()
        } else {
            vec![1.0; control.len()]
        };
        let start = edge.knots[degree];
        let end = edge.knots[control.len()];
        if start.is_finite() && end.is_finite() && end > start {
            let steps = ((control.len() - 1) * 8).clamp(32, 256);
            let points = (0..=steps).filter_map(|step| {
                let u = start + (end - start) * step as f64 / steps as f64;
                de_boor_point(&control, &weights, &edge.knots, degree, u)
            });
            append_sampled(target, points);
            return;
        }
    }
    append_sampled(
        target,
        edge.fit_points.iter().map(|point| [point.x, point.y]),
    );
}

pub(super) fn fill_loops(
    doc: &acadrust::CadDocument,
    entity: &EntityType,
) -> Option<Vec<Vec<[f64; 2]>>> {
    let EntityType::Hatch(hatch) = entity else {
        return None;
    };
    let mut loops = Vec::new();
    for path in &hatch.paths {
        let mut points = Vec::new();
        for edge in &path.edges {
            match edge {
                acadrust::entities::hatch::BoundaryEdge::Line(line) => {
                    append_sampled(
                        &mut points,
                        [[line.start.x, line.start.y], [line.end.x, line.end.y]],
                    );
                }
                acadrust::entities::hatch::BoundaryEdge::Polyline(polyline) => {
                    append_bulge_polyline(&mut points, polyline);
                }
                acadrust::entities::hatch::BoundaryEdge::CircularArc(arc) => {
                    append_circular_arc(&mut points, arc);
                }
                acadrust::entities::hatch::BoundaryEdge::EllipticArc(arc) => {
                    append_elliptic_arc(&mut points, arc);
                }
                acadrust::entities::hatch::BoundaryEdge::Spline(spline) => {
                    append_spline_edge(&mut points, spline);
                }
            }
        }
        if points.len() < 3 {
            for handle in &path.boundary_handles {
                let Some(referenced) = doc.get_entity(*handle) else {
                    continue;
                };
                match referenced {
                    EntityType::Line(line) => points.push([line.start.x, line.start.y]),
                    EntityType::LwPolyline(polyline) => points.extend(
                        polyline
                            .vertices
                            .iter()
                            .map(|vertex| [vertex.location.x, vertex.location.y]),
                    ),
                    EntityType::Polyline2D(polyline) => points.extend(
                        polyline
                            .vertices
                            .iter()
                            .map(|vertex| [vertex.location.x, vertex.location.y]),
                    ),
                    EntityType::Polyline(polyline) => points.extend(
                        polyline
                            .vertices
                            .iter()
                            .map(|vertex| [vertex.location.x, vertex.location.y]),
                    ),
                    EntityType::Circle(circle) => {
                        for index in 0..64 {
                            let angle = index as f64 * std::f64::consts::TAU / 64.0;
                            points.push([
                                circle.center.x + circle.radius * angle.cos(),
                                circle.center.y + circle.radius * angle.sin(),
                            ]);
                        }
                    }
                    EntityType::Arc(arc) => {
                        let (start, end) =
                            normalize_arc_angles(arc.start_angle, arc.end_angle, true)
                                .unwrap_or((0.0, std::f64::consts::TAU));
                        for index in 0..=32 {
                            let angle = start + (end - start) * index as f64 / 32.0;
                            points.push([
                                arc.center.x + arc.radius * angle.cos(),
                                arc.center.y + arc.radius * angle.sin(),
                            ]);
                        }
                    }
                    _ => {}
                }
            }
        }
        if points.len() >= 3 {
            loops.push(points);
        }
    }
    (!loops.is_empty()).then_some(loops)
}

pub(super) fn fill_pattern(entity: &EntityType) -> Option<SceneFillPattern> {
    let EntityType::Hatch(hatch) = entity else {
        return None;
    };
    if hatch.is_solid || hatch.pattern.lines.is_empty() {
        return None;
    }
    Some(SceneFillPattern {
        name: hatch.pattern.name.clone(),
        scale: hatch.pattern_scale,
        angle: hatch.pattern_angle,
        lines: hatch
            .pattern
            .lines
            .iter()
            .map(|line| ScenePatternLine {
                angle: line.angle,
                base: [line.base_point.x, line.base_point.y],
                offset: [line.offset.x, line.offset.y],
                dashes: line.dash_lengths.clone(),
            })
            .collect(),
    })
}

pub(super) fn fill_gradient(entity: &EntityType) -> Option<SceneGradient> {
    let EntityType::Hatch(hatch) = entity else {
        return None;
    };
    let gradient = &hatch.gradient_color;
    if !gradient.enabled || gradient.colors.is_empty() {
        return None;
    }
    Some(SceneGradient {
        angle: gradient.angle,
        name: gradient.name.clone(),
        colors: gradient
            .colors
            .iter()
            .map(|entry| {
                let color = entry
                    .color
                    .rgb()
                    .map(|(r, g, b)| format!("#{r:02x}{g:02x}{b:02x}"))
                    .unwrap_or_else(|| "#808080".to_string());
                (entry.value, color)
            })
            .collect(),
    })
}

pub(super) fn de_boor_point(
    control: &[[f64; 2]],
    weights: &[f64],
    knots: &[f64],
    degree: usize,
    u: f64,
) -> Option<[f64; 2]> {
    let count = control.len();
    if count < 2 || degree == 0 || degree >= count || knots.len() < count + degree + 1 {
        return None;
    }
    if !u.is_finite() || knots.iter().any(|value| !value.is_finite()) {
        return None;
    }
    let last = count - 1;
    let mut span = degree;
    if u >= knots[count] {
        span = last;
    } else {
        while span < last && u >= knots[span + 1] {
            span += 1;
        }
    }
    let weight_at = |index: usize| weights.get(index).copied().unwrap_or(1.0);
    let mut points: Vec<[f64; 3]> = (0..=degree)
        .map(|j| {
            let index = span - degree + j;
            let w = weight_at(index);
            [control[index][0] * w, control[index][1] * w, w]
        })
        .collect();
    for r in 1..=degree {
        for j in (r..=degree).rev() {
            let index = span - degree + j;
            let denominator = knots[index + degree + 1 - r] - knots[index];
            let alpha = if denominator.abs() < 1e-15 {
                0.0
            } else {
                (u - knots[index]) / denominator
            };
            points[j] = [
                points[j - 1][0] * (1.0 - alpha) + points[j][0] * alpha,
                points[j - 1][1] * (1.0 - alpha) + points[j][1] * alpha,
                points[j - 1][2] * (1.0 - alpha) + points[j][2] * alpha,
            ];
        }
    }
    let w = points[degree][2];
    if w.abs() < 1e-15 {
        return None;
    }
    Some([points[degree][0] / w, points[degree][1] / w])
}

fn spline_points(spline: &acadrust::entities::spline::Spline) -> Vec<[f64; 2]> {
    let control: Vec<[f64; 2]> = spline
        .control_points
        .iter()
        .map(|point| [point.x, point.y])
        .collect();
    let degree = spline.degree.max(0) as usize;
    let mut samples =
        if control.len() >= 2 && degree > 0 && spline.knots.len() >= control.len() + degree + 1 {
            let weights: Vec<f64> = if spline.weights.len() == control.len() {
                spline.weights.clone()
            } else {
                vec![1.0; control.len()]
            };
            let start = spline.knots[degree];
            let end = spline.knots[control.len()];
            if start.is_finite() && end.is_finite() && end > start {
                let steps = ((control.len() - 1) * 8).clamp(32, 256);
                let mut result: Vec<[f64; 2]> = Vec::with_capacity(steps + 1);
                for index in 0..=steps {
                    let u = start + (end - start) * index as f64 / steps as f64;
                    if let Some(point) = de_boor_point(&control, &weights, &spline.knots, degree, u)
                    {
                        if result.last().map_or(true, |previous| {
                            (previous[0] - point[0]).abs() > 1e-12
                                || (previous[1] - point[1]).abs() > 1e-12
                        }) {
                            result.push(point);
                        }
                    }
                }
                result
            } else {
                Vec::new()
            }
        } else {
            Vec::new()
        };
    if samples.len() < 2 {
        samples = spline
            .fit_points
            .iter()
            .map(|point| [point.x, point.y])
            .collect();
    }
    if samples.len() < 2 {
        samples = control;
    }
    if spline.flags.closed && samples.len() >= 2 {
        if samples.first() != samples.last() {
            samples.push(samples[0]);
        }
    }
    samples
}

pub(super) fn geometry(entity: &EntityType) -> SceneGeometry {
    match entity {
        EntityType::Point(point) => SceneGeometry {
            kind: "point".into(),
            points: Some(vec![[point.location.x, point.location.y]]),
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
        EntityType::Line(line) => SceneGeometry {
            kind: "line".into(),
            points: Some(vec![point2(&line.start), point2(&line.end)]),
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
        EntityType::LwPolyline(line) => {
            let mut points = Vec::new();
            let vertices: Vec<[f64; 2]> = line
                .vertices
                .iter()
                .map(|vertex| [vertex.location.x, vertex.location.y])
                .collect();
            let bulges: Vec<f64> = line.vertices.iter().map(|vertex| vertex.bulge).collect();
            append_bulges(&mut points, &vertices, &bulges, line.is_closed);
            SceneGeometry {
                kind: "polyline".into(),
                points: Some(points),
                closed: Some(line.is_closed),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            }
        }
        EntityType::Polyline2D(line) => {
            let mut points = Vec::new();
            let vertices: Vec<[f64; 2]> = line
                .vertices
                .iter()
                .map(|vertex| [vertex.location.x, vertex.location.y])
                .collect();
            let bulges: Vec<f64> = line.vertices.iter().map(|vertex| vertex.bulge).collect();
            append_bulges(&mut points, &vertices, &bulges, line.is_closed());
            SceneGeometry {
                kind: "polyline".into(),
                points: Some(points),
                closed: Some(line.is_closed()),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            }
        }
        EntityType::Polyline(line) => SceneGeometry {
            kind: "polyline".into(),
            points: Some(
                line.vertices
                    .iter()
                    .map(|v| [v.location.x, v.location.y])
                    .collect(),
            ),
            closed: Some(line.is_closed()),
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
        EntityType::Shape(shape) => {
            let label = if shape.shape_name.is_empty() {
                format!("SHAPE #{}", shape.shape_number)
            } else {
                shape.shape_name.clone()
            };
            SceneGeometry {
                kind: "text".into(),
                points: None,
                closed: None,
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: Some(label),
                anchor: Some([shape.insertion_point.x, shape.insertion_point.y]),
                height: Some(if shape.size.is_finite() && shape.size > 0.0 {
                    shape.size
                } else {
                    1.0
                }),
                rotation: Some(shape.rotation),
                image_ref: None,
            }
        }
        EntityType::Tolerance(tolerance) => SceneGeometry {
            kind: "text".into(),
            points: None,
            closed: None,
            center: None,
            radius: None,
            start_angle: None,
            end_angle: None,
            text: Some(tolerance.text.clone()),
            anchor: Some([tolerance.insertion_point.x, tolerance.insertion_point.y]),
            height: Some(
                if tolerance.text_height.is_finite() && tolerance.text_height > 0.0 {
                    tolerance.text_height
                } else {
                    1.0
                },
            ),
            rotation: Some(tolerance.direction.y.atan2(tolerance.direction.x)),
            image_ref: None,
        },
        EntityType::Ray(ray) => SceneGeometry {
            kind: "line".into(),
            points: Some(vec![
                [ray.base_point.x, ray.base_point.y],
                [
                    ray.base_point.x + ray.direction.x,
                    ray.base_point.y + ray.direction.y,
                ],
            ]),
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
        EntityType::XLine(xline) => SceneGeometry {
            kind: "line".into(),
            points: Some(vec![
                [
                    xline.base_point.x - xline.direction.x,
                    xline.base_point.y - xline.direction.y,
                ],
                [
                    xline.base_point.x + xline.direction.x,
                    xline.base_point.y + xline.direction.y,
                ],
            ]),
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
        EntityType::Circle(circle) => SceneGeometry {
            kind: "circle".into(),
            points: None,
            closed: None,
            center: Some(point2(&circle.center)),
            radius: Some(circle.radius),
            start_angle: None,
            end_angle: None,
            text: None,
            anchor: None,
            height: None,
            rotation: None,
            image_ref: None,
        },
        EntityType::Arc(arc) => {
            let (start_angle, end_angle) =
                normalize_arc_angles(arc.start_angle, arc.end_angle, true)
                    .unwrap_or((arc.start_angle, arc.end_angle));
            SceneGeometry {
                kind: "arc".into(),
                points: None,
                closed: None,
                center: Some(point2(&arc.center)),
                radius: Some(arc.radius),
                start_angle: Some(start_angle),
                end_angle: Some(end_angle),
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            }
        }
        EntityType::AttributeDefinition(attribute) => SceneGeometry {
            kind: "text".into(),
            points: None,
            closed: None,
            center: None,
            radius: None,
            start_angle: None,
            end_angle: None,
            text: Some(attribute.default_value.clone()),
            anchor: Some(point2(&if attribute.alignment_point.x != 0.0
                || attribute.alignment_point.y != 0.0
            {
                attribute.alignment_point
            } else {
                attribute.insertion_point
            })),
            height: Some(attribute.height),
            rotation: Some(attribute.rotation),
            image_ref: None,
        },
        EntityType::Polyline3D(polyline) => SceneGeometry {
            kind: "polyline".into(),
            points: Some(
                polyline
                    .vertices
                    .iter()
                    .map(|vertex| [vertex.position.x, vertex.position.y])
                    .collect(),
            ),
            closed: Some(polyline.is_closed()),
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
        EntityType::Text(text) => SceneGeometry {
            kind: "text".into(),
            points: None,
            closed: None,
            center: None,
            radius: None,
            start_angle: None,
            end_angle: None,
            text: Some(crate::normalize_mtext(&text.value)),
            anchor: Some(point2(
                &text.alignment_point.unwrap_or(text.insertion_point),
            )),
            height: Some(text.height),
            rotation: Some(text.rotation),
            image_ref: None,
        },
        EntityType::MText(text) => SceneGeometry {
            kind: "text".into(),
            points: None,
            closed: None,
            center: None,
            radius: None,
            start_angle: None,
            end_angle: None,
            text: Some(crate::normalize_mtext(&text.value)),
            anchor: Some(point2(&text.insertion_point)),
            height: Some(text.height),
            rotation: Some(text.rotation),
            image_ref: None,
        },
        EntityType::Hatch(hatch) => {
            let mut points = Vec::new();
            for path in &hatch.paths {
                for edge in &path.edges {
                    match edge {
                        acadrust::entities::hatch::BoundaryEdge::Line(line) => {
                            points.push([line.start.x, line.start.y]);
                            points.push([line.end.x, line.end.y]);
                        }
                        acadrust::entities::hatch::BoundaryEdge::Polyline(polyline) => {
                            points.extend(polyline.vertices.iter().map(|v| [v.x, v.y]));
                        }
                        _ => {}
                    }
                }
            }
            SceneGeometry {
                kind: "fill".into(),
                points: if points.len() >= 3 {
                    Some(points)
                } else {
                    None
                },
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
            }
        }
        EntityType::Ellipse(ellipse) => {
            let major = ellipse.major_axis;
            let minor = [
                -major.y * ellipse.minor_axis_ratio,
                major.x * ellipse.minor_axis_ratio,
            ];
            let (start, end) =
                normalize_arc_angles(ellipse.start_parameter, ellipse.end_parameter, true)
                    .unwrap_or((0.0, std::f64::consts::TAU));
            let steps = 64;
            let points = (0..=steps).map(|step| {
                let t = start + (end - start) * (step as f64 / steps as f64);
                let (sin, cos) = t.sin_cos();
                [
                    ellipse.center.x + major.x * cos + minor[0] * sin,
                    ellipse.center.y + major.y * cos + minor[1] * sin,
                ]
            });
            let mut points = points.collect::<Vec<_>>();
            let full = end - start >= std::f64::consts::TAU - 1e-6;
            if full && points.len() > 2 {
                points.pop();
            }
            SceneGeometry {
                kind: "polyline".into(),
                points: Some(points),
                closed: Some(full),
                center: None,
                radius: None,
                start_angle: None,
                end_angle: None,
                text: None,
                anchor: None,
                height: None,
                rotation: None,
                image_ref: None,
            }
        }
        EntityType::Solid(solid) => {
            let mut points = vec![
                [solid.first_corner.x, solid.first_corner.y],
                [solid.second_corner.x, solid.second_corner.y],
                [solid.third_corner.x, solid.third_corner.y],
            ];
            if solid.fourth_corner != solid.third_corner {
                points.push([solid.fourth_corner.x, solid.fourth_corner.y]);
            }
            SceneGeometry {
                kind: "fill".into(),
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
            }
        }
        EntityType::Face3D(face) => {
            let mut points = vec![
                [face.first_corner.x, face.first_corner.y],
                [face.second_corner.x, face.second_corner.y],
                [face.third_corner.x, face.third_corner.y],
            ];
            if face.fourth_corner != face.third_corner {
                points.push([face.fourth_corner.x, face.fourth_corner.y]);
            }
            SceneGeometry {
                kind: "polyline".into(),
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
            }
        }
        EntityType::MLine(mline) => SceneGeometry {
            kind: "polyline".into(),
            points: Some(
                mline
                    .vertices
                    .iter()
                    .map(|vertex| [vertex.position.x, vertex.position.y])
                    .collect(),
            ),
            closed: Some(mline.flags.bits() & 2 != 0),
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
        EntityType::Spline(spline) => SceneGeometry {
            kind: "polyline".into(),
            points: Some(spline_points(spline)),
            closed: Some(spline.flags.closed),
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
        EntityType::RasterImage(image) => SceneGeometry {
            kind: "image".into(),
            points: Some(
                image
                    .corners()
                    .iter()
                    .map(|point| [point.x, point.y])
                    .collect(),
            ),
            closed: Some(true),
            center: None,
            radius: None,
            start_angle: None,
            end_angle: None,
            text: Some(image.file_path.clone()),
            anchor: None,
            height: None,
            rotation: None,
            image_ref: None,
        },
        EntityType::Leader(leader) => {
            if leader.vertices.len() >= 2 {
                SceneGeometry {
                    kind: "polyline".into(),
                    points: Some(
                        leader
                            .vertices
                            .iter()
                            .map(|point| [point.x, point.y])
                            .collect(),
                    ),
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
                }
            } else {
                SceneGeometry {
                    kind: "unsupported".into(),
                    points: None,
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
                }
            }
        }
        EntityType::Wipeout(wipeout) => {
            if !wipeout
                .flags
                .contains(acadrust::entities::WipeoutDisplayFlags::SHOW_IMAGE)
            {
                SceneGeometry {
                    kind: "unsupported".into(),
                    points: None,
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
                }
            } else {
                let use_clip = wipeout.clipping_enabled
                    && wipeout
                        .flags
                        .contains(acadrust::entities::WipeoutDisplayFlags::USE_CLIPPING_BOUNDARY)
                    && wipeout.clip_boundary_vertices.len() >= 2;
                let points: Vec<[f64; 2]> = if use_clip {
                    let vertices =
                        if wipeout.clip_type == acadrust::entities::WipeoutClipType::Rectangular {
                            let anchor = wipeout.clip_boundary_vertices[0];
                            let other = wipeout.clip_boundary_vertices[1];
                            vec![
                                acadrust::types::Vector2::new(anchor.x, anchor.y),
                                acadrust::types::Vector2::new(other.x, anchor.y),
                                acadrust::types::Vector2::new(other.x, other.y),
                                acadrust::types::Vector2::new(anchor.x, other.y),
                            ]
                        } else {
                            wipeout.clip_boundary_vertices.clone()
                        };
                    vertices
                        .iter()
                        .map(|point| {
                            let world = wipeout.insertion_point
                                + wipeout.u_vector * (point.x + wipeout.size.x * 0.5)
                                + wipeout.v_vector * (wipeout.size.y * 0.5 - point.y);
                            [world.x, world.y]
                        })
                        .collect()
                } else {
                    wipeout
                        .corners()
                        .iter()
                        .map(|point| [point.x, point.y])
                        .collect()
                };
                SceneGeometry {
                    kind: if wipeout.clip_mode == acadrust::entities::WipeoutClipMode::Inside {
                        "wipeout_inverted".into()
                    } else {
                        "wipeout".into()
                    },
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
                }
            }
        }
        EntityType::Viewport(viewport) => SceneGeometry {
            kind: "rect".into(),
            points: Some(vec![
                [
                    viewport.center.x - viewport.width / 2.0,
                    viewport.center.y - viewport.height / 2.0,
                ],
                [
                    viewport.center.x + viewport.width / 2.0,
                    viewport.center.y + viewport.height / 2.0,
                ],
            ]),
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
        EntityType::Table(table) => SceneGeometry {
            kind: "rect".into(),
            points: Some({
                let values = bbox(&EntityType::Table(table.clone()));
                match values {
                    Some(v) => vec![[v[0], v[1]], [v[3], v[4]]],
                    None => vec![
                        point2(&table.insertion_point),
                        point2(&table.insertion_point),
                    ],
                }
            }),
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
        _ => SceneGeometry {
            kind: "unsupported".into(),
            points: None,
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
    }
}

#[cfg(test)]
mod tests {
    use super::{geometry, normalize_arc_angles};
    use acadrust::entities::{EntityType, LwPolyline, Ray, Shape, Tolerance, XLine};
    use acadrust::types::Vector2;
    use acadrust::types::Vector3;

    #[test]
    fn arc_angles_are_normalized_and_guarded() {
        let (start, end) = normalize_arc_angles(10.0, 1.0, true).unwrap();
        assert!(end > start);
        assert!(end - start <= std::f64::consts::TAU + 1e-6);
        let (start, end) = normalize_arc_angles(f64::NAN, 1.0, true).unwrap_or((0.0, 0.0));
        assert_eq!((start, end), (0.0, 0.0));
        let (start, end) = normalize_arc_angles(0.0, 0.0, true).unwrap();
        assert!((end - start - std::f64::consts::TAU).abs() < 1e-9);
        let (start, end) = normalize_arc_angles(0.0, std::f64::consts::FRAC_PI_2, false)
            .expect("clockwise arc must be accepted");
        assert!(end < start);
        assert!(end - start > -std::f64::consts::TAU - 1e-9);
    }

    #[test]
    fn lwpolyline_bulge_is_sampled() {
        let mut line = LwPolyline::new();
        line.add_vertex(acadrust::entities::LwVertex::with_bulge(
            Vector2::new(0.0, 0.0),
            1.0,
        ));
        line.add_vertex(acadrust::entities::LwVertex::with_bulge(
            Vector2::new(10.0, 0.0),
            0.0,
        ));
        let geometry = geometry(&EntityType::LwPolyline(line));
        assert_eq!(geometry.kind, "polyline");
        let points = geometry.points.as_ref().unwrap();
        assert!(points.len() > 2);
        // Positive bulge = CCW = below the left-to-right chord.
        let mid = points
            .iter()
            .min_by(|a, b| (a[0] - 5.0).abs().total_cmp(&(b[0] - 5.0).abs()))
            .unwrap();
        assert!(
            mid[1] < 0.0,
            "bulge direction must be clockwise on screen: {mid:?}"
        );
    }

    #[test]
    fn fallback_geometry_for_ray_xline_shape_tolerance() {
        let ray = geometry(&EntityType::Ray(Ray::new(
            Vector3::new(1.0, 2.0, 0.0),
            Vector3::UNIT_X,
        )));
        assert_eq!(ray.kind, "line");
        assert_eq!(ray.points.unwrap()[0], [1.0, 2.0]);

        let xline = geometry(&EntityType::XLine(XLine::new(
            Vector3::new(1.0, 2.0, 0.0),
            Vector3::UNIT_Y,
        )));
        assert_eq!(xline.kind, "line");
        assert_eq!(xline.points.unwrap().len(), 2);

        let shape = geometry(&EntityType::Shape(Shape::with_name(
            Vector3::new(4.0, 5.0, 0.0),
            "ARROW",
            2.0,
        )));
        assert_eq!(shape.kind, "text");
        assert_eq!(shape.text.as_deref(), Some("ARROW"));
        assert_eq!(shape.anchor, Some([4.0, 5.0]));

        let tolerance = geometry(&EntityType::Tolerance(Tolerance::with_text(
            Vector3::new(7.0, 8.0, 0.0),
            "%%v0.5",
        )));
        assert_eq!(tolerance.kind, "text");
        assert_eq!(tolerance.text.as_deref(), Some("%%v0.5"));
        assert_eq!(tolerance.anchor, Some([7.0, 8.0]));
    }
}
