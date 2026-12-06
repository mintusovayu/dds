pub(super) fn point_in_polygon(point: [f64; 2], polygon: &[[f64; 2]]) -> bool {
    if polygon.len() < 3 {
        return false;
    }
    let mut inside = false;
    let mut j = polygon.len() - 1;
    for i in 0..polygon.len() {
        let xi = polygon[i][0];
        let yi = polygon[i][1];
        let xj = polygon[j][0];
        let yj = polygon[j][1];
        let intersects = ((yi > point[1]) != (yj > point[1]))
            && (point[0] < (xj - xi) * (point[1] - yi) / (yj - yi) + xi);
        if intersects {
            inside = !inside;
        }
        j = i;
    }
    inside
}

pub(super) fn segment_intersections(a: [f64; 2], b: [f64; 2], polygon: &[[f64; 2]]) -> Vec<f64> {
    let mut values = Vec::new();
    for i in 0..polygon.len() {
        let c = polygon[i];
        let d = polygon[(i + 1) % polygon.len()];
        let den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0]);
        if den.abs() < 1e-15 {
            continue;
        }
        let t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den;
        let u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den;
        if (0.0..=1.0).contains(&t) && (0.0..=1.0).contains(&u) {
            values.push(t);
        }
    }
    values
}

pub(super) fn clip_segment_intervals(
    a: [f64; 2],
    b: [f64; 2],
    polygon: &[[f64; 2]],
) -> Vec<(f64, f64)> {
    let mut candidates = segment_intersections(a, b, polygon);
    if point_in_polygon(a, polygon) {
        candidates.push(0.0);
    }
    if point_in_polygon(b, polygon) {
        candidates.push(1.0);
    }
    candidates.sort_by(|left, right| left.partial_cmp(right).unwrap_or(std::cmp::Ordering::Equal));
    candidates.dedup_by(|left, right| (*left - *right).abs() < 1e-12);
    let mut intervals = Vec::new();
    for pair in candidates.windows(2) {
        let t0 = pair[0];
        let t1 = pair[1];
        if t1 - t0 < 1e-12 {
            continue;
        }
        let mid = (t0 + t1) * 0.5;
        let point = [a[0] + (b[0] - a[0]) * mid, a[1] + (b[1] - a[1]) * mid];
        if point_in_polygon(point, polygon) {
            intervals.push((t0, t1));
        }
    }
    intervals
}

pub(super) fn clip_polyline_polygon(
    points: &[[f64; 2]],
    polygon: &[[f64; 2]],
    closed: bool,
) -> Vec<Vec<[f64; 2]>> {
    let mut pairs: Vec<[[f64; 2]; 2]> = points.windows(2).map(|pair| [pair[0], pair[1]]).collect();
    if closed && points.len() >= 2 {
        pairs.push([points[points.len() - 1], points[0]]);
    }
    let mut paths: Vec<Vec<[f64; 2]>> = Vec::new();
    let mut current: Vec<[f64; 2]> = Vec::new();
    for pair in pairs {
        for (t0, t1) in clip_segment_intervals(pair[0], pair[1], polygon) {
            let start = [
                pair[0][0] + (pair[1][0] - pair[0][0]) * t0,
                pair[0][1] + (pair[1][1] - pair[0][1]) * t0,
            ];
            let end = [
                pair[0][0] + (pair[1][0] - pair[0][0]) * t1,
                pair[0][1] + (pair[1][1] - pair[0][1]) * t1,
            ];
            if current.last().is_none_or(|previous| {
                (previous[0] - start[0]).abs() > 1e-9 || (previous[1] - start[1]).abs() > 1e-9
            }) {
                if current.len() >= 2 {
                    paths.push(std::mem::take(&mut current));
                } else {
                    current.clear();
                }
                current.push(start);
            }
            current.push(end);
        }
    }
    if current.len() >= 2 {
        paths.push(current);
    }
    paths
}

pub(super) fn clip_loop_polygon(points: &[[f64; 2]], clip: &[[f64; 2]]) -> Vec<[f64; 2]> {
    if clip.len() < 3 {
        return points.to_vec();
    }
    let mut current = points.to_vec();
    let area: f64 = (0..clip.len())
        .map(|i| {
            let a = clip[i];
            let b = clip[(i + 1) % clip.len()];
            a[0] * b[1] - b[0] * a[1]
        })
        .sum();
    let orientation = if area >= 0.0 { 1.0 } else { -1.0 };
    for i in 0..clip.len() {
        let a = clip[i];
        let b = clip[(i + 1) % clip.len()];
        if current.is_empty() {
            break;
        }
        let inside = |p: [f64; 2]| {
            let cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
            cross * orientation >= -1e-12
        };
        let mut next = Vec::new();
        for index in 0..current.len() {
            let p = current[index];
            let q = current[(index + 1) % current.len()];
            let pin = inside(p);
            let qin = inside(q);
            if pin {
                next.push(p);
            }
            if pin != qin {
                let dx = q[0] - p[0];
                let dy = q[1] - p[1];
                let denominator = dx * (b[1] - a[1]) - dy * (b[0] - a[0]);
                if denominator.abs() > 1e-15 {
                    let t = ((a[0] - p[0]) * (b[1] - a[1]) - (a[1] - p[1]) * (b[0] - a[0]))
                        / denominator;
                    next.push([p[0] + t * dx, p[1] + t * dy]);
                }
            }
        }
        current = next;
    }
    current
}

pub(super) fn clip_segment_rect(a: [f64; 2], b: [f64; 2], rect: [f64; 4]) -> Option<[[f64; 2]; 2]> {
    let [left, bottom, right, top] = rect;
    if left > right || bottom > top {
        return None;
    }
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let mut t0 = 0.0f64;
    let mut t1 = 1.0f64;
    let checks = [
        (-dx, a[0] - left),
        (dx, right - a[0]),
        (-dy, a[1] - bottom),
        (dy, top - a[1]),
    ];
    for (p, q) in checks {
        if p.abs() < 1e-15 {
            if q < 0.0 {
                return None;
            }
            continue;
        }
        let r = q / p;
        if p < 0.0 {
            t0 = t0.max(r);
        } else {
            t1 = t1.min(r);
        }
        if t0 > t1 {
            return None;
        }
    }
    Some([
        [a[0] + dx * t0, a[1] + dy * t0],
        [a[0] + dx * t1, a[1] + dy * t1],
    ])
}

#[cfg(test)]
mod tests {
    use super::clip_segment_rect;

    #[test]
    fn clips_infinite_segment_to_rectangle() {
        let segment = clip_segment_rect([-10.0, 5.0], [20.0, 5.0], [0.0, 0.0, 10.0, 10.0]);
        assert_eq!(segment, Some([[0.0, 5.0], [10.0, 5.0]]));

        let outside = clip_segment_rect([-10.0, 20.0], [20.0, 20.0], [0.0, 0.0, 10.0, 10.0]);
        assert_eq!(outside, None);
    }
}
