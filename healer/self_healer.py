import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
import joblib
import pandas as pd
import requests

PROM_INSTANT_URL = "http://localhost:9090/api/v1/query"
APP_BASE_URL = "http://localhost:8000"


def instant_query(promql: str, container_name: str = "sample-api") -> float:
    q = promql.format(name=container_name)
    resp = requests.get(PROM_INSTANT_URL, params={"query": q}, timeout=10)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("status") != "success":
        return 0.0
    result = payload["data"]["result"]
    if not result:
        return 0.0
    return float(result[0]["value"][1])


def fetch_current_row(container_name: str) -> dict:
    mem_ws = instant_query('container_memory_working_set_bytes{{name="{name}"}}', container_name)
    cpu_rate = instant_query('rate(container_cpu_usage_seconds_total{{name="{name}"}}[30s])', container_name)
    cpu_throttled = instant_query('rate(container_cpu_cfs_throttled_seconds_total{{name="{name}"}}[30s])', container_name)
    net_rx = instant_query('rate(container_network_receive_bytes_total{{name="{name}"}}[30s])', container_name)
    net_tx = instant_query('rate(container_network_transmit_bytes_total{{name="{name}"}}[30s])', container_name)

    t0 = time.perf_counter()
    try:
        r = requests.get(f"{APP_BASE_URL}/health", timeout=5)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        http_ok = 1 if r.status_code == 200 else 0
    except requests.RequestException:
        latency_ms = 5000.0
        http_ok = 0

    return {
        "epoch_sec": time.time(),
        "mem_working_set_mb": round(mem_ws / (1024 * 1024), 3),
        "cpu_cores_rate": round(cpu_rate, 5),
        "cpu_throttled_rate": round(cpu_throttled, 5),
        "net_rx_kbps": round(net_rx / 1024.0, 3),
        "net_tx_kbps": round(net_tx / 1024.0, 3),
        "health_latency_ms": round(latency_ms, 2),
        "health_ok": http_ok,
    }


def build_feature_df(history: list[dict], feature_cols: list[str]) -> pd.DataFrame:
    df = pd.DataFrame(history).sort_values("epoch_sec").reset_index(drop=True)
    df["mem_delta_mb"] = df["mem_working_set_mb"].diff().fillna(0.0)
    df["mem_roll_mean_mb"] = df["mem_working_set_mb"].rolling(window=3, min_periods=1).mean()
    df["cpu_roll_mean"] = df["cpu_cores_rate"].rolling(window=3, min_periods=1).mean()
    return df.tail(1)[feature_cols].fillna(0.0)


def execute_remediation(container_name: str, action: str, dry_run: bool) -> bool:
    if dry_run:
        print(f"  [DRY-RUN] Would execute '{action}' on '{container_name}'")
        return True

    if action == "reset_and_restart":
        try:
            requests.post(f"{APP_BASE_URL}/fault/reset", timeout=3)
        except requests.RequestException:
            pass
        res = subprocess.run(
            ["docker", "restart", container_name],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return res.returncode == 0
    return False


def log_audit(audit_path: Path, record: dict):
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Guarded self-healing loop for containerized services.")
    parser.add_argument("--model-path", default="ml/model.joblib")
    parser.add_argument("--container", default="sample-api")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--consecutive-triggers", type=int, default=2)
    parser.add_argument("--cooldown-sec", type=float, default=45.0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--audit-log", default="data/healing_audit.jsonl")
    args = parser.parse_args()

    bundle = joblib.load(args.model_path)
    model = bundle["model"]
    feature_cols = bundle["features"]
    audit_path = Path(args.audit_log)

    history: list[dict] = []
    streak = 0
    last_heal_ts = 0.0

    print(
        f"Starting Self-Healer for '{args.container}' "
        f"(dry_run={args.dry_run}, streak={args.consecutive_triggers}, cooldown={args.cooldown_sec}s)"
    )

    while True:
        row = fetch_current_row(args.container)
        history.append(row)
        history = history[-10:]

        X_live = build_feature_df(history, feature_cols)
        pred = int(model.predict(X_live)[0])
        prob = float(model.predict_proba(X_live)[0][1]) if hasattr(model, "predict_proba") else float(pred)

        if pred == 1:
            streak += 1
        else:
            streak = 0

        now_ts = time.time()
        elapsed_since_heal = now_ts - last_heal_ts
        healed = False

        print(
            f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
            f"mem={row['mem_working_set_mb']:6.1f}MB | cpu={row['cpu_cores_rate']:.4f} | "
            f"lat={row['health_latency_ms']:5.1f}ms | pred={pred} (p={prob:.2f}) | streak={streak}"
        )

        if streak >= args.consecutive_triggers and elapsed_since_heal >= args.cooldown_sec:
            ok = execute_remediation(args.container, "reset_and_restart", dry_run=args.dry_run)
            healed = ok
            last_heal_ts = time.time()
            streak = 0
            log_audit(
                audit_path,
                {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "container": args.container,
                    "action": "reset_and_restart",
                    "dry_run": args.dry_run,
                    "success": ok,
                    "prob": round(prob, 4),
                    "telemetry": row,
                },
            )
            print(f"  -> Remediation executed (success={ok}), cooling down for {args.cooldown_sec}s.")

        time.sleep(args.interval)


if __name__ == "__main__":
    main()
