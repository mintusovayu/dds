use acadrust::{DwgReader, EntityType};
fn main() {
    let path = std::env::args().nth(1).unwrap();
    let mut r = DwgReader::from_file(std::path::Path::new(&path)).unwrap();
    let doc = r.read().unwrap();
    for record in doc.block_records.iter() {
        if !record.name.starts_with("*Paper_Space") {
            continue;
        }
        println!("LAYOUT {:?} {}", record.name, record.handle.value());
        for e in doc.entities_in_block(&record.name) {
            if let EntityType::Viewport(v) = e {
                println!("VP id={} on={} off={} center={:?} wh=({},{}) view_center={:?} view_h={} twist={} status={:?}",
                    v.id, v.status.is_on, v.status.is_off, (v.center.x,v.center.y), v.width, v.height,
                    (v.view_center.x,v.view_center.y), v.view_height, v.twist_angle, v.status);
            }
        }
    }
}
