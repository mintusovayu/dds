use acadrust::entities::acis::{SabReader, SatParser, SatPoint};
use acadrust::entities::{AcisData, EntityType};
use acadrust::types::Vector3;

fn point(value: &Vector3) -> [f64; 2] {
    [value.x, value.y]
}

fn path(points: &[Vector3]) -> Option<Vec<[f64; 2]>> {
    if points.len() < 2 {
        return None;
    }
    let projected: Vec<[f64; 2]> = points.iter().map(point).take(4096).collect();
    (projected.len() >= 2).then_some(projected)
}

fn acis_paths(data: &AcisData) -> Vec<Vec<[f64; 2]>> {
    let document = if !data.sat_data.trim().is_empty() {
        SatParser::parse(&data.sat_data).ok()
    } else if !data.sab_data.is_empty() {
        SabReader::read(&data.sab_data).ok()
    } else {
        None
    };
    let Some(document) = document else {
        return Vec::new();
    };
    let mut points: Vec<Option<[f64; 2]>> = vec![None; document.records.len()];
    for vertex in document.vertices() {
        let Some(index) = vertex.point().index() else {
            continue;
        };
        let Some(record) = document.records.get(index) else {
            continue;
        };
        let Some(point) = SatPoint::from_record(record) else {
            continue;
        };
        let (x, y, _) = point.position();
        if x.is_finite() && y.is_finite() {
            points[index] = Some([x, y]);
        }
    }
    let mut result = Vec::new();
    for edge in document.edges().into_iter().take(20000) {
        let (Some(start), Some(end)) = (
            edge.start_vertex()
                .index()
                .and_then(|index| points.get(index).copied().flatten()),
            edge.end_vertex()
                .index()
                .and_then(|index| points.get(index).copied().flatten()),
        ) else {
            continue;
        };
        if start != end {
            result.push(vec![start, end]);
        }
    }
    result
}

fn mesh_paths(vertices: &[Vector3], edges: &[(usize, usize)]) -> Vec<Vec<[f64; 2]>> {
    let mut result = Vec::new();
    for &(start, end) in edges.iter().take(20000) {
        if start < vertices.len() && end < vertices.len() {
            result.push(vec![point(&vertices[start]), point(&vertices[end])]);
        }
    }
    result
}

/// Project available ACIS/mesh wireframe data to the XY scene plane.
///
/// This deliberately uses only public acadrust entity data (`wires`, mesh
/// vertices/edges/faces) and does not require the optional wgpu renderer.
pub(super) fn paths(entity: &EntityType) -> Option<Vec<Vec<[f64; 2]>>> {
    let paths = match entity {
        EntityType::Solid3D(value) => {
            let mut result: Vec<Vec<[f64; 2]>> = value
                .wires
                .iter()
                .filter_map(|wire| path(&wire.points))
                .collect();
            if result.is_empty() {
                result = acis_paths(&value.acis_data);
            }
            result
        }
        EntityType::Region(value) => {
            let mut result: Vec<Vec<[f64; 2]>> = value
                .wires
                .iter()
                .filter_map(|wire| path(&wire.points))
                .collect();
            if result.is_empty() {
                result = acis_paths(&value.acis_data);
            }
            result
        }
        EntityType::Body(value) => {
            let mut result: Vec<Vec<[f64; 2]>> = value
                .wires
                .iter()
                .filter_map(|wire| path(&wire.points))
                .collect();
            if result.is_empty() {
                result = acis_paths(&value.acis_data);
            }
            result
        }
        EntityType::Surface(value) => {
            let mut result: Vec<Vec<[f64; 2]>> = value
                .wires
                .iter()
                .filter_map(|wire| path(&wire.points))
                .collect();
            if result.is_empty() {
                result = acis_paths(&value.acis_data);
            }
            result
        }
        EntityType::Mesh(value) => {
            let edges: Vec<(usize, usize)> = if value.edges.is_empty() {
                value
                    .faces
                    .iter()
                    .flat_map(|face| {
                        face.vertices.iter().enumerate().map(|(index, start)| {
                            (*start, face.vertices[(index + 1) % face.vertices.len()])
                        })
                    })
                    .collect()
            } else {
                value
                    .edges
                    .iter()
                    .map(|edge| (edge.start, edge.end))
                    .collect()
            };
            mesh_paths(&value.vertices, &edges)
        }
        EntityType::PolyfaceMesh(value) => {
            let mut result = Vec::new();
            for face in &value.faces {
                let mut indices = Vec::new();
                for index in [face.index1, face.index2, face.index3, face.index4] {
                    let index = index.unsigned_abs() as usize;
                    if index > 0 && index <= value.vertices.len() {
                        indices.push(index - 1);
                    }
                }
                if indices.len() < 2 {
                    continue;
                }
                indices.push(indices[0]);
                result.push(
                    indices
                        .iter()
                        .map(|index| point(&value.vertices[*index].location))
                        .collect(),
                );
            }
            result
        }
        EntityType::PolygonMesh(value) => {
            let m = value.m_vertex_count.max(0) as usize;
            let n = value.n_vertex_count.max(0) as usize;
            let mut result = Vec::new();
            if m > 0 && n > 0 {
                for row in 0..n {
                    for column in 0..m.saturating_sub(1) {
                        let index = row * m + column;
                        if index + 1 < value.vertices.len() {
                            result.push(vec![
                                point(&value.vertices[index].location),
                                point(&value.vertices[index + 1].location),
                            ]);
                        }
                    }
                }
                for column in 0..m {
                    for row in 0..n.saturating_sub(1) {
                        let index = row * m + column;
                        if index + m < value.vertices.len() {
                            result.push(vec![
                                point(&value.vertices[index].location),
                                point(&value.vertices[index + m].location),
                            ]);
                        }
                    }
                }
            }
            result
        }
        _ => return None,
    };
    (!paths.is_empty()).then_some(paths)
}

#[cfg(test)]
mod tests {
    use super::paths;
    use acadrust::entities::{EntityType, Mesh, MeshEdge, Solid3D, Wire};
    use acadrust::types::Vector3;

    #[test]
    fn solid_wires_project_to_scene_paths() {
        let mut solid = Solid3D::new();
        solid.wires.push(Wire::from_points(vec![
            Vector3::new(0.0, 0.0, 0.0),
            Vector3::new(10.0, 0.0, 0.0),
        ]));
        let result = paths(&EntityType::Solid3D(solid)).unwrap();
        assert_eq!(result, vec![vec![[0.0, 0.0], [10.0, 0.0]]]);
    }

    #[test]
    fn mesh_edges_project_to_segments() {
        let mesh = Mesh::from_triangles(
            vec![
                Vector3::new(0.0, 0.0, 0.0),
                Vector3::new(1.0, 0.0, 0.0),
                Vector3::new(0.0, 1.0, 0.0),
            ],
            &[(0, 1, 2)],
        );
        let result = paths(&EntityType::Mesh(mesh)).unwrap();
        assert!(!result.is_empty());
        assert!(result.iter().all(|path| path.len() == 2));
    }

    #[test]
    fn mesh_without_vertices_has_no_paths() {
        let mut mesh = Mesh::new();
        mesh.edges.push(MeshEdge::new(0, 1));
        assert!(paths(&EntityType::Mesh(mesh)).is_none());
    }
}
