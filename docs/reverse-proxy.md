# DDS reverse proxy and TLS deployment

DDS supervisor must not be exposed directly. The supported topology:

```text
browser --HTTPS--> nginx/IIS (443) --HTTP loopback--> DDS supervisor (127.0.0.1:8000)
```

The supervisor remains the only process that owns the public port;
the application worker listens on a private internal port.

Target-specific runbook and ready PowerShell scripts:
[`reports/p4-network-2026-12-03/README.md`](../reports/p4-network-2026-12-03/README.md).

## 1. Bind supervisor to loopback

In `config.json`:

```json
{
  "dds": {
    "host": "127.0.0.1",
    "port": 8000
  }
}
```

Do **not** set `DDS_SUPERVISOR_ALLOW_REMOTE=1` for this topology.
If a remote reverse proxy is unavoidable, set it explicitly and
restrict the supervisor port by firewall to that proxy only.

## 2. Trusted proxies

Supervisor canonical client IP:

```text
DDS_TRUSTED_PROXY_CIDRS=127.0.0.1/32,::1/128
```

Application security settings:

```json
{
  "security": {
    "trusted_proxies": ["127.0.0.1/32", "::1/128"],
    "headers_enabled": true,
    "hsts_seconds": 31536000
  }
}
```

`X-Forwarded-For` is never trusted. The supervisor accepts
`X-Real-IP` only from a trusted peer and forwards a canonical
`X-DDS-Client-IP` to the worker. The application accepts
`X-Forwarded-Proto: https` only from a trusted proxy.

## 3. nginx example

```nginx
server {
    listen 443 ssl http2;
    server_name dds.example.local;

    ssl_certificate     /etc/nginx/tls/dds.crt;
    ssl_certificate_key /etc/nginx/tls/dds.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_prefer_server_ciphers off;

    client_max_body_size 100m;
    proxy_read_timeout 300s;
    proxy_send_timeout 300s;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        # Preserve the external Host (including a non-standard port) so
        # the CSRF OriginGuard can compare it with the browser Origin.
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_buffering off;          # SSE
    }
}

server {
    listen 80;
    server_name dds.example.local;
    return 301 https://$host$request_uri;
}
```

`proxy_buffering off` is required for `/api/scan/progress` SSE.
`Host`/`X-Forwarded-Host` must preserve the hostname (and non-standard
port) the browser uses; otherwise same-origin POST forms can return
`403 Cross-site request rejected`.
`client_max_body_size` must not exceed the supervisor 100 MiB body
cap.

## 4. Windows firewall

Only the proxy port is public; the supervisor port is loopback-only:

```powershell
New-NetFirewallRule -DisplayName "DDS HTTPS" -Direction Inbound `
  -Protocol TCP -LocalPort 443 -Action Allow
New-NetFirewallRule -DisplayName "DDS block direct 8000" -Direction Inbound `
  -Protocol TCP -LocalPort 8000 -Action Block
```

Verify from another host:

```powershell
Test-NetConnection 192.168.0.151 -Port 8000   # must fail
Test-NetConnection 192.168.0.151 -Port 443    # must work
```

## 5. Supervisor action token

All admin mutations require:

```text
DDS_SUPERVISOR_ACTION_TOKEN=<strong random value>
```

or a file (preferred for rotation):

```text
DDS_SUPERVISOR_ACTION_TOKEN_FILE=C:\DDS\secrets\supervisor-token.txt
```

The file is read per request; rotate by atomically replacing it.
Restrict ACL to the DDS service account only. Without a token every
admin action is denied, including loopback.

## 6. Cookies and HSTS

When the trusted proxy sends `X-Forwarded-Proto: https`:

- session/opt-out cookies get `Secure`;
- the response gets `Strict-Transport-Security: max-age=...`;
- HTTP-to-HTTPS redirect is done by nginx.

Do not enable HSTS for an HTTP-only deployment.

## 7. Deployment gate and canary

Before switching release:

```bash
python tools/deploy_gate.py \
  --release dist/dds-1.1.96.zip \
  --sha256 <sha256> \
  --db C:/DDS/app/dds_base/dds_database.db \
  --expected-schema 31 \
  --backup-dir C:/DDS/app/dds_base/backups
```

Then:

1. stop DDS;
2. verify rollback checkpoint;
3. deploy release;
4. start with supervisor on loopback;
5. canary 1–2 users through TLS;
6. verify ready/search/scan/SSE;
7. full rollout;
8. hypercare 24–48 h;
9. rollback on any critical failure.
