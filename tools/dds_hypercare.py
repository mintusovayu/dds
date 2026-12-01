"""Hypercare-проверка DDS: health, ready, metrics, backup, search."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def _get_json(
    opener: urllib.request.OpenerDirector,
    url: str,
    *,
    timeout: float,
) -> tuple[int, dict[str, Any]]:
    try:
        with opener.open(url, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {"detail": raw.decode("utf-8", "replace")}
        return exc.code, payload


def login(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    username: str,
    password: str,
    *,
    timeout: float,
) -> int:
    data = urllib.parse.urlencode(
        {"username": username, "password": password, "next": "/"}
    ).encode()
    request = urllib.request.Request(
        base_url.rstrip("/") + "/login",
        data=data,
        method="POST",
    )
    with opener.open(request, timeout=timeout) as response:
        return response.status


def evaluate(
    *,
    health: dict[str, Any],
    ready: dict[str, Any],
    metrics: dict[str, Any] | None,
    search_total: int | None,
    min_results: int,
    max_backup_age_hours: float,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    errors: list[str] = []

    def add(name: str, ok: bool, detail: str, severity: str = "critical") -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "severity": severity})
        if not ok:
            errors.append(f"{name}: {detail}")

    add("health", health.get("status") == "ok", str(health.get("status")))
    add("ready", ready.get("status") == "ready", str(ready.get("status")))
    if search_total is not None:
        add(
            "search",
            search_total >= min_results,
            f"results={search_total}, min={min_results}",
        )
    warnings: list[str] = []
    if metrics is not None:
        db = metrics.get("database", {})
        add("database", bool(db.get("exists")), f"exists={db.get('exists')}")
        backup = metrics.get("backup", {})
        age = backup.get("age_hours")
        if age is None:
            add("backup", False, "backup отсутствует")
        else:
            ok = float(age) <= max_backup_age_hours
            add(
                "backup",
                ok,
                f"age_hours={age}, max={max_backup_age_hours}",
                severity="warning" if ok else "critical",
            )
        for alert in metrics.get("alerts", []):
            severity = "critical" if alert.get("severity") == "critical" else "warning"
            text = f"{alert.get('code')}: {alert.get('message')}"
            if severity == "critical":
                errors.append(text)
            else:
                warnings.append(text)
            checks.append({"name": "alert", "ok": False, "detail": text, "severity": severity})
    else:
        warnings.append("metrics недоступны; backup/disk/scan не проверены")
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def check_once(
    *,
    base_url: str,
    username: str,
    password: str,
    query: str,
    min_results: int,
    max_backup_age_hours: float,
    timeout: float,
) -> dict[str, Any]:
    opener = _opener()
    result: dict[str, Any] = {
        "base_url": base_url,
        "health": {},
        "ready": {},
        "metrics": None,
        "search_total": None,
    }
    try:
        status, result["health"] = _get_json(
            opener, base_url.rstrip("/") + "/api/healthz", timeout=timeout
        )
        result["health"]["_status_code"] = status
        status, result["ready"] = _get_json(
            opener, base_url.rstrip("/") + "/api/readyz", timeout=timeout
        )
        result["ready"]["_status_code"] = status
    except Exception as exc:
        result["transport_error"] = str(exc)
        return {
            **result,
            **evaluate(
                health=result["health"],
                ready=result["ready"],
                metrics=None,
                search_total=None,
                min_results=min_results,
                max_backup_age_hours=max_backup_age_hours,
            ),
        }
    if username:
        try:
            login(opener, base_url, username, password, timeout=timeout)
            metrics_status, metrics = _get_json(
                opener, base_url.rstrip("/") + "/api/system/metrics", timeout=timeout
            )
            if metrics_status == 200:
                result["metrics"] = metrics
            if query:
                search_url = (
                    base_url.rstrip("/")
                    + "/api/search?"
                    + urllib.parse.urlencode({"q": query, "page": 1, "page_size": 1})
                )
                search_status, search = _get_json(opener, search_url, timeout=timeout)
                if search_status == 200:
                    result["search_total"] = int(search.get("total", 0))
        except urllib.error.HTTPError as exc:
            result["auth_error"] = f"{exc.code}: {exc.read().decode('utf-8', 'replace')}"
        except Exception as exc:
            result["auth_error"] = str(exc)
    return {
        **result,
        **evaluate(
            health=result["health"],
            ready=result["ready"],
            metrics=result["metrics"],
            search_total=result["search_total"],
            min_results=min_results,
            max_backup_age_hours=max_backup_age_hours,
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DDS hypercare check")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default=os.environ.get("DDS_HYPERCARE_USER", ""))
    parser.add_argument(
        "--password-env",
        default="DDS_HYPERCARE_PASSWORD",
        help="Имя env с паролем (не передавайте пароль аргументом).",
    )
    parser.add_argument("--query", default="гидро")
    parser.add_argument("--min-results", type=int, default=1)
    parser.add_argument("--max-backup-age-hours", type=float, default=36.0)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    password = os.environ.get(args.password_env, "")
    try:
        result = check_once(
            base_url=args.base_url,
            username=args.username,
            password=password,
            query=args.query,
            min_results=args.min_results,
            max_backup_age_hours=args.max_backup_age_hours,
            timeout=args.timeout,
        )
    except Exception as exc:
        result = {"ok": False, "errors": [str(exc)], "warnings": [], "checks": []}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
