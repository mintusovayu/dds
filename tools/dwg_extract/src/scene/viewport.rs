use super::clip::{clip_loop_polygon, clip_polyline_polygon, point_in_polygon};
use super::{SceneClip, SceneEntity};

pub(super) struct PaperViewport {
    pub(super) id: i16,
    pub(super) center: [f64; 2],
    pub(super) width: f64,
    pub(super) height: f64,
    pub(super) view_center: [f64; 2],
    pub(super) view_target: [f64; 2],
    pub(super) view_height: f64,
    pub(super) twist: f64,
    pub(super) clip: Option<Vec<[f64; 2]>>,
}

impl PaperViewport {
    pub(super) fn clip_points(&self) -> Vec<[f64; 2]> {
        self.clip.clone().unwrap_or_else(|| {
            let bounds = self.bounds();
            vec![
                [bounds[0], bounds[1]],
                [bounds[2], bounds[1]],
                [bounds[2], bounds[3]],
                [bounds[0], bounds[3]],
            ]
        })
    }

    pub(super) fn bounds(&self) -> [f64; 4] {
        [
            self.center[0] - self.width / 2.0,
            self.center[1] - self.height / 2.0,
            self.center[0] + self.width / 2.0,
            self.center[1] + self.height / 2.0,
        ]
    }

    pub(super) fn valid(&self) -> bool {
        self.width.is_finite()
            && self.height.is_finite()
            && self.view_height.is_finite()
            && self.view_height > 0.0
            && self.width > 0.0
            && self.height > 0.0
            && self.center[0].is_finite()
            && self.center[1].is_finite()
            && self.view_center[0].is_finite()
            && self.view_center[1].is_finite()
            && self.view_target[0].is_finite()
            && self.view_target[1].is_finite()
    }

    pub(super) fn scale(&self) -> f64 {
        self.height / self.view_height
    }

    fn model_center(&self) -> [f64; 2] {
        // VIEWCTR is DCS-relative; VIEWTARGET is the WCS origin of that view.
        [
            self.view_center[0] + self.view_target[0],
            self.view_center[1] + self.view_target[1],
        ]
    }

    pub(super) fn transform_point(&self, point: [f64; 2]) -> [f64; 2] {
        let s = self.scale();
        let center = self.model_center();
        let dx = (point[0] - center[0]) * s;
        let dy = (point[1] - center[1]) * s;
        let (sin, cos) = self.twist.sin_cos();
        [
            self.center[0] + dx * cos - dy * sin,
            self.center[1] + dx * sin + dy * cos,
        ]
    }

    pub(super) fn contains(&self, bbox: &[f64]) -> bool {
        if bbox.len() != 6 {
            return true;
        }
        let corners = [
            self.transform_point([bbox[0], bbox[1]]),
            self.transform_point([bbox[0], bbox[4]]),
            self.transform_point([bbox[3], bbox[1]]),
            self.transform_point([bbox[3], bbox[4]]),
        ];
        let min_x = corners
            .iter()
            .map(|point| point[0])
            .fold(f64::INFINITY, f64::min);
        let max_x = corners
            .iter()
            .map(|point| point[0])
            .fold(f64::NEG_INFINITY, f64::max);
        let min_y = corners
            .iter()
            .map(|point| point[1])
            .fold(f64::INFINITY, f64::min);
        let max_y = corners
            .iter()
            .map(|point| point[1])
            .fold(f64::NEG_INFINITY, f64::max);
        let left = self.center[0] - self.width / 2.0;
        let right = self.center[0] + self.width / 2.0;
        let bottom = self.center[1] - self.height / 2.0;
        let top = self.center[1] + self.height / 2.0;
        !(max_x < left || min_x > right || max_y < bottom || min_y > top)
    }

    pub(super) fn transform_bbox(&self, bbox: &[f64]) -> Option<Vec<f64>> {
        if bbox.len() != 6 {
            return None;
        }
        let corners = [
            self.transform_point([bbox[0], bbox[1]]),
            self.transform_point([bbox[0], bbox[4]]),
            self.transform_point([bbox[3], bbox[1]]),
            self.transform_point([bbox[3], bbox[4]]),
        ];
        let min_x = corners.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
        let min_y = corners.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
        let max_x = corners
            .iter()
            .map(|p| p[0])
            .fold(f64::NEG_INFINITY, f64::max);
        let max_y = corners
            .iter()
            .map(|p| p[1])
            .fold(f64::NEG_INFINITY, f64::max);
        Some(vec![min_x, min_y, bbox[2], max_x, max_y, bbox[5]])
    }

    pub(super) fn transform_entity(&self, entity: &SceneEntity) -> Vec<SceneEntity> {
        if entity.geometry.kind == "unsupported" {
            return Vec::new();
        }
        let bbox = entity.bbox.as_deref();
        if let Some(values) = bbox {
            if !self.contains(values) {
                return Vec::new();
            }
        }
        let mut geometry = entity.geometry.clone();
        if let Some(points) = &mut geometry.points {
            for point in points.iter_mut() {
                *point = self.transform_point(*point);
            }
        }
        if let Some(center) = geometry.center {
            geometry.center = Some(self.transform_point(center));
        }
        if let Some(radius) = &mut geometry.radius {
            *radius *= self.scale().abs();
        }
        if let Some(angle) = &mut geometry.start_angle {
            *angle += self.twist;
        }
        if let Some(angle) = &mut geometry.end_angle {
            *angle += self.twist;
        }
        if let Some(anchor) = geometry.anchor {
            geometry.anchor = Some(self.transform_point(anchor));
        }
        if let Some(height) = &mut geometry.height {
            *height *= self.scale().abs();
        }
        if let Some(rotation) = &mut geometry.rotation {
            *rotation += self.twist;
        }
        let mut text_layout = entity.text_layout.clone();
        if let Some(layout) = &mut text_layout {
            if let Some(width) = &mut layout.width {
                *width *= self.scale().abs();
            }
        }
        let clip_points = self.clip_points();
        let mut fill_loops = entity.fill_loops.clone();
        if geometry.kind == "text" {
            if let Some(anchor) = geometry.anchor {
                if !point_in_polygon(anchor, &clip_points) {
                    return Vec::new();
                }
            }
        }
        if geometry.kind == "fill"
            || geometry.kind == "wipeout"
            || geometry.kind == "wipeout_inverted"
        {
            let mut loops = entity.fill_loops.clone();
            if let Some(values) = &mut loops {
                for points in values.iter_mut() {
                    for point in points.iter_mut() {
                        *point = self.transform_point(*point);
                    }
                    *points = clip_loop_polygon(points, &clip_points);
                }
                values.retain(|points| points.len() >= 3);
            }
            fill_loops = loops;
            if let Some(points) = &mut geometry.points {
                *points = clip_loop_polygon(points, &clip_points);
                if points.len() < 3 {
                    return Vec::new();
                }
            }
        }
        let mut line_type = entity.line_type.clone();
        if let Some(value) = &mut line_type {
            value.scale *= self.scale().abs();
        }
        let mut fill_pattern = entity.fill_pattern.clone();
        if let Some(pattern) = &mut fill_pattern {
            for line in &mut pattern.lines {
                let base = self.transform_point(line.base);
                line.base = base;
                line.offset[0] *= self.scale().abs();
                line.offset[1] *= self.scale().abs();
                for dash in &mut line.dashes {
                    *dash *= self.scale().abs();
                }
                line.angle += self.twist;
            }
        }
        let subpaths = if geometry.kind == "line" || geometry.kind == "polyline" {
            let points = geometry.points.as_deref().unwrap_or(&[]);
            clip_polyline_polygon(points, &clip_points, geometry.closed.unwrap_or(false))
        } else {
            geometry
                .points
                .clone()
                .map(|points| vec![points])
                .unwrap_or_else(|| vec![Vec::new()])
        };
        let mut result = Vec::new();
        for (index, points) in subpaths.into_iter().enumerate() {
            if geometry.kind != "line" && geometry.kind != "polyline" || points.len() >= 2 {
            } else {
                continue;
            }
            let mut clipped_geometry = geometry.clone();
            clipped_geometry.closed = Some(
                geometry.kind == "polyline"
                    && geometry.closed.unwrap_or(false)
                    && points.first() == points.last()
                    && points.len() >= 3,
            );
            clipped_geometry.points = if points.is_empty() {
                None
            } else {
                Some(points)
            };
            let handle = if index == 0 {
                format!("vp{}:{}", self.id, entity.handle)
            } else {
                format!("vp{}:{}:clip{}", self.id, entity.handle, index)
            };
            result.push(SceneEntity {
                handle,
                layout: entity.layout.clone(),
                space: "paper".to_string(),
                bbox: self.transform_bbox(entity.bbox.as_deref().unwrap_or(&[])),
                geometry: clipped_geometry,
                text_layout: text_layout.clone(),
                fill_pattern: fill_pattern.clone(),
                fill_loops: fill_loops.clone(),
                hatch_loops: fill_loops.clone(),
                line_type: line_type.clone(),
                viewport_id: Some(self.id),
                model_units_per_paper: None,
                clip: Some(SceneClip {
                    points: clip_points.clone(),
                }),
                ..entity.clone()
            });
        }
        result
    }
}

#[cfg(test)]
mod tests {
    use super::PaperViewport;

    fn viewport(view_center: [f64; 2], view_target: [f64; 2]) -> PaperViewport {
        PaperViewport {
            id: 2,
            center: [100.0, 200.0],
            width: 100.0,
            height: 50.0,
            view_center,
            view_target,
            view_height: 500.0,
            twist: 0.0,
            clip: None,
        }
    }

    #[test]
    fn transform_uses_target_plus_dcs_center() {
        let vp = viewport([-1000.0, -2000.0], [3000.0, 4000.0]);
        assert_eq!(vp.model_center(), [2000.0, 2000.0]);
        assert_eq!(vp.transform_point([2000.0, 2000.0]), [100.0, 200.0]);
        assert_eq!(vp.transform_point([2100.0, 2100.0]), [110.0, 210.0]);
    }

    #[test]
    fn zero_target_keeps_legacy_center() {
        let vp = viewport([1000.0, 2000.0], [0.0, 0.0]);
        assert_eq!(vp.model_center(), [1000.0, 2000.0]);
    }
}
