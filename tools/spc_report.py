import json
import os
import shutil
import statistics
import subprocess
import sys
from urllib import error, parse, request

API_URL = os.getenv("TELEMETRY_API_URL", "http://127.0.0.1:5080").rstrip("/")
RUN_ID = os.getenv("RUN_ID", "RUN-PG-01")


def fetch_yield(api_url: str, run_id: str) -> dict:
    url = f"{api_url}/api/analytics/yield/{parse.quote(run_id, safe='')}"
    try:
        with request.urlopen(url, timeout=4.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        print(
            f"[ERROR] Telemetry API returned HTTP {exc.code} for run '{run_id}' ({url}).",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    except (error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        print(
            f"[ERROR] Cannot connect to Telemetry API ({api_url}): {reason}",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"[ERROR] Invalid payload from Telemetry API: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


def parse_pg_config() -> dict[str, str] | None:
    conn_str = os.getenv("ConnectionStrings__TelemetryDb", "").strip()
    dsn_url = (os.getenv("DATABASE_URL") or os.getenv("PG_DSN") or "").strip()
    pg_host = os.getenv("PGHOST", "").strip()
    pg_db = os.getenv("PGDATABASE", "").strip()

    if not (conn_str or dsn_url or pg_host or pg_db):
        return None

    cfg = {
        "host": os.getenv("PGHOST", "127.0.0.1"),
        "port": os.getenv("PGPORT", "5432"),
        "dbname": os.getenv("PGDATABASE", "jetson_lab"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", ""),
    }

    if conn_str:
        key_map = {
            "host": "host",
            "server": "host",
            "port": "port",
            "database": "dbname",
            "username": "user",
            "user id": "user",
            "userid": "user",
            "user": "user",
            "password": "password",
        }
        for part in conn_str.split(";"):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            mapped = key_map.get(k.strip().lower())
            if mapped and v.strip():
                cfg[mapped] = v.strip()
        return cfg

    if dsn_url:
        parsed = parse.urlparse(dsn_url)
        if parsed.hostname:
            cfg["host"] = parsed.hostname
        if parsed.port:
            cfg["port"] = str(parsed.port)
        if parsed.path.lstrip("/"):
            cfg["dbname"] = parsed.path.lstrip("/")
        if parsed.username:
            cfg["user"] = parse.unquote(parsed.username)
        if parsed.password is not None:
            cfg["password"] = parse.unquote(parsed.password)
        return cfg

    return cfg


def fetch_defect_summary(cfg: dict[str, str], run_id: str) -> list[tuple[str, int]]:
    sql_param = (
        "SELECT COALESCE(NULLIF(TRIM(defect_code), ''), 'UNSPECIFIED') AS code, COUNT(*) AS cnt "
        "FROM inspection_results "
        "WHERE run_id = %s AND (NOT passed OR defect_code IS NOT NULL) "
        "GROUP BY 1 ORDER BY cnt DESC, code ASC;"
    )
    for mod_name in ("psycopg", "psycopg2"):
        try:
            mod = __import__(mod_name)
        except ImportError:
            continue
        with mod.connect(
            host=cfg["host"],
            port=int(cfg["port"]),
            dbname=cfg["dbname"],
            user=cfg["user"],
            password=cfg["password"],
            connect_timeout=4,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute(sql_param, (run_id,))
                return [(str(code), int(cnt)) for code, cnt in cur.fetchall()]

    psql_bin = shutil.which("psql")
    if not psql_bin:
        raise RuntimeError("neither psycopg/psycopg2 nor psql is installed")

    # psql variable interpolation (:'run_id') only runs on stdin, not -c
    psql_sql = (
        "SELECT COALESCE(NULLIF(TRIM(defect_code), ''), 'UNSPECIFIED') AS code, COUNT(*) AS cnt "
        "FROM inspection_results "
        "WHERE run_id = :'run_id' AND (NOT passed OR defect_code IS NOT NULL) "
        "GROUP BY 1 ORDER BY cnt DESC, code ASC;\n"
    )
    env = {**os.environ, "PGCONNECT_TIMEOUT": "4"}
    if cfg["password"]:
        env["PGPASSWORD"] = cfg["password"]

    proc = subprocess.run(
        [
            psql_bin,
            "-X",
            "-q",
            "-A",
            "-t",
            "-F",
            "\t",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            cfg["host"],
            "-p",
            str(cfg["port"]),
            "-U",
            cfg["user"],
            "-d",
            cfg["dbname"],
            "-v",
            f"run_id={run_id}",
        ],
        input=psql_sql,
        text=True,
        capture_output=True,
        env=env,
        timeout=5.0,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"psql exited {proc.returncode}").strip()
        raise RuntimeError(err.splitlines()[0])

    rows: list[tuple[str, int]] = []
    for line in proc.stdout.splitlines():
        if "\t" not in line:
            continue
        code, cnt = line.split("\t", 1)
        rows.append((code.strip(), int(cnt.strip())))
    return rows


def main() -> None:
    data = fetch_yield(API_URL, RUN_ID)

    total = int(data.get("total", 0))
    passed = int(data.get("passed", 0))
    failed = int(data.get("failed", 0))
    yield_pct = float(data.get("yieldPercent", 0.0))

    p_bar = (failed / total) if total > 0 else 0.0
    # p-chart 3-sigma control limits (approximation using current batch size n=total)
    sigma_p = ((p_bar * (1.0 - p_bar)) / total) ** 0.5 if total > 0 else 0.0
    ucl = min(1.0, p_bar + 3.0 * sigma_p)
    lcl = max(0.0, p_bar - 3.0 * sigma_p)

    # Optional historical series via env: YIELD_HISTORY="62.5,68.75,75.0"
    hist_raw = os.getenv("YIELD_HISTORY", "").strip()
    hist_summary = ""
    if hist_raw:
        try:
            vals = [float(x) for x in hist_raw.split(",") if x.strip()]
        except ValueError as exc:
            print(f"[WARN] Invalid YIELD_HISTORY ignored: {exc}", file=sys.stderr)
            vals = []
        if len(vals) >= 2:
            mean_y = statistics.mean(vals)
            stdev_y = statistics.stdev(vals)
            hist_summary = f"history_mean={mean_y:.2f}% stdev={stdev_y:.2f}%"

    print(f"RUN={RUN_ID} total={total} pass={passed} fail={failed} yield={yield_pct:.2f}%")
    print(f"p-chart (n={total}): p_bar={p_bar:.4f} LCL={lcl:.4f} UCL={ucl:.4f}")
    if hist_summary:
        print(f"series: {hist_summary}")

    pg_cfg = parse_pg_config()
    if pg_cfg is not None:
        try:
            defects = fetch_defect_summary(pg_cfg, RUN_ID)
        except Exception as exc:
            print(
                f"[WARN] Defect summary unavailable (PostgreSQL): {exc}",
                file=sys.stderr,
            )
        else:
            if defects:
                summary = ", ".join(f"{code}={cnt}" for code, cnt in defects)
                print(f"defects: {summary}")
            else:
                print("defects: none")


if __name__ == "__main__":
    main()
