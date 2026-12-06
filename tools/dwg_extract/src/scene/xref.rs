use std::cell::RefCell;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};

use acadrust::{CadDocument, DwgReader};

use super::{collect, SceneEntity};

#[derive(Default, Clone, Copy)]
struct Stats {
    resolved: usize,
    failed: usize,
}

thread_local! {
    static STATS: RefCell<Stats> = const { RefCell::new(Stats { resolved: 0, failed: 0 }) };
    static STACK: RefCell<Vec<PathBuf>> = const { RefCell::new(Vec::new()) };
}

static CACHE: OnceLock<Mutex<HashMap<(PathBuf, u64, u64), Arc<CadDocument>>>> = OnceLock::new();

pub(super) fn reset_stats() {
    STATS.with(|value| *value.borrow_mut() = Stats::default());
    STACK.with(|value| value.borrow_mut().clear());
}

pub(super) fn stats() -> (usize, usize) {
    STATS.with(|value| {
        let value = value.borrow();
        (value.resolved, value.failed)
    })
}

fn bump(resolved: bool) {
    STATS.with(|value| {
        let mut value = value.borrow_mut();
        if resolved {
            value.resolved += 1;
        } else {
            value.failed += 1;
        }
    });
}

fn load_document(path: &Path) -> Option<Arc<CadDocument>> {
    let metadata = std::fs::metadata(path).ok()?;
    let key = (
        path.to_path_buf(),
        metadata.len(),
        metadata
            .modified()
            .ok()
            .and_then(|value| value.duration_since(std::time::UNIX_EPOCH).ok())
            .map(|value| value.as_nanos() as u64)
            .unwrap_or(0),
    );
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    {
        let guard = cache.lock().ok()?;
        if let Some(document) = guard.get(&key) {
            return Some(document.clone());
        }
    }
    let mut reader = DwgReader::from_file(path).ok()?;
    let document = Arc::new(reader.read().ok()?);
    if let Ok(mut guard) = cache.lock() {
        if guard.len() >= 8 {
            guard.clear();
        }
        guard.insert(key, document.clone());
    }
    Some(document)
}

fn roots(host: &Path) -> Vec<PathBuf> {
    let mut values = Vec::new();
    if let Some(parent) = host.parent() {
        values.push(parent.to_path_buf());
    }
    if let Ok(raw) = std::env::var("DDS_DWG_XREF_ROOTS") {
        // Use the platform path-list separator. This keeps Windows drive
        // letters (C:\...) intact instead of splitting on the colon.
        for item in std::env::split_paths(&raw) {
            if !item.as_os_str().is_empty() {
                values.push(item);
            }
        }
    }
    values
}

fn resolve_path(host: &Path, raw: &str) -> Option<PathBuf> {
    if raw.is_empty() || raw.contains('\0') {
        return None;
    }
    let requested = Path::new(raw);
    let mut candidates = Vec::new();
    if requested.is_absolute() {
        candidates.push(requested.to_path_buf());
    } else {
        if let Some(parent) = host.parent() {
            candidates.push(parent.join(requested));
        }
        for root in roots(host) {
            candidates.push(root.join(requested));
        }
    }
    for candidate in candidates {
        let Ok(resolved) = candidate.canonicalize() else {
            continue;
        };
        if resolved
            .extension()
            .and_then(|value| value.to_str())
            .map(|value| value.eq_ignore_ascii_case("dwg"))
            != Some(true)
        {
            continue;
        }
        if !resolved.is_file() {
            continue;
        }
        if resolved
            .metadata()
            .map(|value| value.len())
            .unwrap_or(u64::MAX)
            > 256 * 1024 * 1024
        {
            continue;
        }
        if roots(host).iter().any(|root| resolved.starts_with(root)) {
            return Some(resolved);
        }
    }
    None
}

/// Resolve a top-level external reference into host-layout entities.
///
/// Only external model-space content is expanded. Nested xrefs are not
/// recursively resolved yet; the block path records the source.
pub(super) fn collect_xref(
    host_doc: &acadrust::CadDocument,
    host_path: &Path,
    insert: &acadrust::entities::Insert,
    space: &str,
    layout: &str,
    block_path: &[String],
    depth: usize,
    out: &mut Vec<SceneEntity>,
) -> bool {
    if depth > 16 {
        return false;
    }
    let Some(record) = host_doc
        .block_records
        .iter()
        .find(|record| record.name == insert.block_name)
    else {
        return false;
    };
    if !(record.flags.is_xref || record.flags.is_external) || record.xref_path.is_empty() {
        return false;
    }
    let Some(path) = resolve_path(host_path, &record.xref_path) else {
        bump(false);
        return false;
    };
    if STACK.with(|stack| stack.borrow().iter().any(|item| item == &path)) {
        bump(false);
        return false;
    }
    STACK.with(|stack| stack.borrow_mut().push(path.clone()));
    let Some(document) = load_document(&path) else {
        STACK.with(|stack| {
            stack.borrow_mut().pop();
        });
        bump(false);
        return false;
    };
    let bind = std::env::var("DDS_DWG_XREF_BIND")
        .map(|value| matches!(value.trim(), "1" | "true" | "yes" | "on"))
        .unwrap_or(false);
    let transform = insert.get_transform();
    let mut inserted = false;
    let mut path_parts = block_path.to_vec();
    if !bind {
        path_parts.push(insert.block_name.clone());
    }
    if let Some(model) = document
        .block_records
        .iter()
        .find(|item| item.name == "*Model_Space")
    {
        for entity in document.entities_in_block(&model.name) {
            let mut entity = entity.clone();
            entity.as_entity_mut().apply_transform(&transform);
            let common = entity.as_entity_mut().common_mut();
            if !bind {
                common.layer = format!("{}|{}", insert.block_name, common.layer);
            }
            collect(
                &document,
                &entity,
                space,
                layout,
                &path_parts,
                depth + 1,
                out,
                &path,
            );
            inserted = true;
        }
    }
    STACK.with(|stack| {
        stack.borrow_mut().pop();
    });
    if inserted {
        bump(true);
    } else {
        bump(false);
    }
    inserted
}

#[cfg(test)]
mod tests {
    use super::resolve_path;
    use std::fs;

    #[test]
    fn resolves_relative_xref_and_rejects_outside() {
        let root = std::env::temp_dir().join(format!("dds-xref-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(&root).unwrap();
        let host = root.join("host.dwg");
        fs::write(&host, b"x").unwrap();
        let inside = root.join("ref.dwg");
        fs::write(&inside, b"x").unwrap();
        assert_eq!(
            resolve_path(&host, "ref.dwg"),
            Some(inside.canonicalize().unwrap())
        );

        let outside = root
            .parent()
            .unwrap()
            .join(format!("dds-xref-outside-{}.dwg", std::process::id()));
        fs::write(&outside, b"x").unwrap();
        let raw = outside.to_string_lossy().to_string();
        assert_eq!(resolve_path(&host, &raw), None);
        let _ = fs::remove_file(outside);
        let _ = fs::remove_dir_all(&root);
    }
}
