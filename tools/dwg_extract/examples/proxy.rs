use acadrust::{DwgReader, EntityType};
use std::path::Path;
fn main() {
    let path = std::env::args().nth(1).unwrap();
    let mut r = DwgReader::from_file(Path::new(&path)).unwrap();
    let doc = r.read().unwrap();
    for record in doc.block_records.iter() {
        for e in doc.entities_in_block(&record.name) {
            if let EntityType::Extended(x) = e {
                println!(
                    "EXT in {:?} handle={:?} data={:?} graphic={}",
                    record.name,
                    x.common.handle,
                    x.data,
                    x.common.graphic_data.as_ref().map(|v| v.len()).unwrap_or(0)
                );
                if let Some(g) = x.common.proxy_graphics() {
                    println!(
                        " records={} {:?}",
                        g.records.len(),
                        g.records.iter().take(5).collect::<Vec<_>>()
                    );
                }
            }
        }
    }
}
