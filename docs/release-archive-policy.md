# Release archive policy

## Principle

A release archive is a **runtime artifact**, not a source snapshot.
It must install DDS on a clean target and must not contain tests, data,
reports, development tooling, caches or secrets.

The single source of truth is the whitelist in
`dds_web/bootstrap/release_manager.py::_RELEASE_*`.

## Allowed content

```text
run.py
requirements.txt
config.json.example
dds_core/
dds_web/
deploy/
tools/dwg_extract/bin/dds-dwg-extract.exe
tools/dds_backup_job.py
docs/default_references.json
release_manifest.json      # generated, needed by verify/update
```

Everything else is excluded, including:

```text
testdata/  tests/  reports/  docs/ (except default_references.json)
utils/  scripts/  root schemas/  assets/ (when empty)
config.json  .env  *.db  *.log  *.pptx  *.xlsx  coverage*
caches: .venv/.git/.pytest_cache/.mypy_cache/.ruff_cache/.cargo-*
```

`deploy/` is included because systemd/nginx/Windows service templates
are deployment inputs. It is not imported by the Python application.

## Required properties

1. Archive name: `dds-<version>.zip`.
2. Version equals `dds_core.domain.config.APP_VERSION` and
   `pyproject.toml`.
3. `release_manifest.json` must contain every archived file and its
   SHA-256.
4. `RELEASE-SHA256.txt` is external and contains the archive SHA-256.
5. The archive must not contain absolute paths, symlinks or files from
   the excluded list.
6. A clean install is: empty target directory + archive + Python 3.12+.
   `deploy/windows/install.ps1` creates `.venv`, runtime directories,
   `config.json` and installs `requirements.txt`.
7. `target_prepare_windows.ps1` supports both update and clean target
   bootstrapping: if `run.py`/`config.json` are absent it deploys the
   release, creates runtime directories, `.venv`, config and an initial
   admin password. `deploy/windows/install.ps1` remains the minimal
   clean installer.

## Verification

```bash
python tools/dds_release.py build --root . --output dist
python tools/dds_release.py verify dist/dds-<version>.zip
unzip -l dist/dds-<version>.zip          # must match the whitelist
```

On Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1 `
  -InstallRoot C:\DDS\app `
  -ReleaseZip C:\DDS\dds-<version>.zip `
  -RdDirectory D:\РД
```

## Regression gate

`tests/test_release_manager.py::test_release_contains_only_runtime_files`
fails if a non-runtime path enters the archive. Update the whitelist and
the test in the same change if a new runtime file is genuinely needed.
