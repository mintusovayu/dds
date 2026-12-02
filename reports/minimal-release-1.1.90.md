# DDS 1.1.90 — minimal release

## Archive

```text
dist/dds-1.1.90.zip
files:    244
size:     995 491 bytes
sha256:   1e9300ed440532fece2d2b200b92a0c2ac118044007747a5f5aa71dcaa11be56
```

Contents:

```text
dds_core/
dds_web/
run.py
release_manifest.json
```

`dds_web/templates`, `dds_web/static` (themes, JS, logo, design.css)
are included inside `dds_web`.

Explicitly not included:

- tests;
- reports;
- docs/default references;
- `dds_base`;
- `config.json`;
- `.venv`;
- `requirements.txt`.

The existing target `docs/default_references.json` and TQR registry
remain in place; they are not overwritten by the minimal archive.

## Local run

Extracted to:

```text
/home/amin/workspace/dds/.dds-min-1.1.90
```

Started with the project venv against a temporary config:

```text
http://127.0.0.1:8010
```

Verified:

- `/api/readyz` → `ready`;
- schema → 29;
- documents → 154060;
- login → 200;
- search `гидро` → results;
- `/api/themes` → dark, coffee, green, nord, ocean;
- `design.css` → 200;
- file extension chips and date layout work.

Expected warning: the minimal archive has no `docs/`, so reference-data
warnings are emitted locally. The target already contains these files.

Screenshot:

`reports/design-implementation-2026-12-02/renders/minimal-1.1.90.png`

## Target artifact

The same minimal archive was uploaded to:

```text
\\192.168.0.151\Share\DDS_CUTOVER\dds-1.1.90.zip
```

with `.sha256` and `.manifest.json`. Remote hash matches.

Target backup is now complete:

```text
dds_backup_20261202_012956.db.xz.json
quick_check: ok
schema_version: 28
documents: 154311
```

Deployment script (also updated to the new minimal hash):

```text
C:\DDS\app\deploy-1.1.90.ps1
```

It is safe to run now; it verifies the backup metadata before stopping
DDS.

## Target result

Deployment completed on target:

```text
app: 1.1.90
schema_version: 29
documents: 154311
status: ready
```

External target check passed: `http://192.168.0.151:8000/`.
