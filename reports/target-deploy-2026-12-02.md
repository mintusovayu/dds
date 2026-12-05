# Target deployment 2026-12-02

Target: `192.168.0.151`  
Release: `dds-1.1.90.zip`  
SHA-256: `1e9300ed440532fece2d2b200b92a0c2ac118044007747a5f5aa71dcaa11be56`  
Files: 244

## Completed

- Release 1.1.90 built and verified.
- Uploaded to:
  `\\192.168.0.151\Share\DDS_CUTOVER\dds-1.1.90.zip`
  + `.sha256` + `.manifest.json`.
- Remote SHA-256 re-downloaded and matched locally.
- Deployment runbook uploaded:
  `\\192.168.0.151\Share\DDS_CUTOVER\DEPLOY-1.1.90.md`.
- Target state:
  - app code was updated to 1.1.90;
  - application is currently stopped;
  - config is valid UTF-8 (BOM removed);
  - DB is still schema 28, 154311 documents;
  - DB size 19,141,136,384 bytes.
- Minimal code set copied into `C:/DDS/app`:
  `dds_core`, `dds_web`, `run.py`.
- Target backup completed: `quick_check=ok`.
- Target backup completed:
  `dds_backup_20261202_012956.db.xz` + `.json`;
  `quick_check=ok`, schema28, documents154311.

## Access state

- `DDS_APP` share → `C:\DDS\app` is writable from the deployment host.
- Start/stop of the target DDS service still requires an administrator
  action on the target.
- SMB `C$`/`D$` remain denied; RDP is valid but not authorized by policy.

## Ready to apply

The target backup is complete and the deployment script is uploaded.
Run on target as administrator:

```powershell
powershell -ExecutionPolicy Bypass -File C:\DDS\app\deploy-1.1.90.ps1
```

The script verifies the backup metadata before stopping DDS, deploys
the minimal release, migrates schema 28→29, removes retired themes and
starts the service.

Expected result:

```text
app: 1.1.90
schema: 29
documents: 154311
status: ready
```

## 2026-12-02: deployment result

Deployment script completed:

```text
schema_version: 29
documents: 154311
status: ready
DEPLOY OK
```

Application app version is 1.1.90 (confirmed by target event log).
Target logs show `app.started` with schema 29.

Local target check succeeded (`127.0.0.1:8000`). From the deployment
host, TCP 8000 is currently closed while SMB 445 is open, so the
remaining item is Windows Firewall / listener binding on target.

Diagnostic command on target:

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen |
    Select-Object LocalAddress,LocalPort,OwningProcess
```

If `LocalAddress` is `0.0.0.0` or `::`, open the firewall:

```powershell
New-NetFirewallRule -DisplayName "DDS HTTP 8000" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000
```

## 2026-12-02: verification from deployment host

Target is reachable externally:

```text
GET http://192.168.0.151:8000/api/readyz -> 200
status: ready
schema_version: 29
documents: 154311
```

UI verification:

- login page 200, logo present;
- login succeeds;
- search `гидро` returns 11 rows;
- file type chip: PDF;
- object codes 42 / 06b / 06a / 04a readable;
- themes: coffee, dark, green, nord, ocean;
- active theme stylesheet has build hash;
- result table has no vertical overflow at 1440×900.

Screenshot:

`reports/design-implementation-2026-12-02/renders/target-deployed-1.1.90.png`

Remote access is provided by the supervisor opt-in
`DDS_SUPERVISOR_ALLOW_REMOTE=1`; firewall should remain restricted to
the trusted LAN.

## Phase G complete

Target is on 1.1.91 / schema 30; see
`reports/phaseG-target-rollout-2026-12-02.md`.
