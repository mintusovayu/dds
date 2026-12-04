use acadrust::{DwgReader, EntityType};
use std::path::Path;
fn main() {
    let path = std::env::args().nth(1).unwrap();
    let mut r = DwgReader::from_file(Path::new(&path)).unwrap();
    let doc = r.read().unwrap();
    println!(
        "layers={} blocks={}",
        doc.layers.len(),
        doc.block_records.len()
    );
    for record in doc.block_records.iter() {
        let entities: Vec<&EntityType> = doc.entities_in_block(&record.name).collect();
        if entities.is_empty() {
            continue;
        }
        let mut kinds = std::collections::BTreeMap::new();
        let mut minx = f64::INFINITY;
        let mut miny = f64::INFINITY;
        let mut maxx = f64::NEG_INFINITY;
        let mut maxy = f64::NEG_INFINITY;
        for e in &entities {
            let k = e.as_entity().entity_type().to_string();
            *kinds.entry(k).or_insert(0) += 1;
            let b = e.as_entity().bounding_box();
            if b.min.x.is_finite() {
                minx = minx.min(b.min.x);
                miny = miny.min(b.min.y);
                maxx = maxx.max(b.max.x);
                maxy = maxy.max(b.max.y);
            }
        }
        println!(
            "BLOCK {:?} handle={} n={} kinds={:?} bounds=({:.1},{:.1})-({:.1},{:.1})",
            record.name,
            record.handle.value(),
            entities.len(),
            kinds,
            minx,
            miny,
            maxx,
            maxy
        );
    }
    for record in doc.block_records.iter() {
        let entities: Vec<&EntityType> = doc.entities_in_block(&record.name).collect();
        for e in entities {
            if let EntityType::Insert(i) = e {
                println!(
                    "INSERT in {:?} -> {:?} at ({:.1},{:.1})",
                    record.name, i.block_name, i.insert_point.x, i.insert_point.y
                );
            }
        }
    }
}
