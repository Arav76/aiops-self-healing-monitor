import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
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


def sample_snapshot(container_name: str, label: str, run_id: str) -> dict:
    mem_ws = instant_query('container_memory_working_set_bytes{{name="{name}"}}', container_name)
    cpu_rate = instant_query('rate(container_cpu_usage_seconds_total{{name="{name}"}}[30s])', container_name)
    cpu_throttled = instant_query('rate(container_cpu_cfs_throttled_seconds_total{{name="{name}"}}[30s])', container_name)
    net_rx = instant_query('rate(container_network_receive_bytes_total{{name="{name}"}}[30s])', container_name)
    net_tx = instant_query('rate(container_network_transmit_bytes_total{{name="{name}"}}[30s])', container_name)

    start_req = time.perf_counter()
    try:
        r = requests.get(f"{APP_BASE_URL}/health", timeout=5)
        latency_ms = (time.perf_counter() - start_req) * 1000.0
        http_ok = 1 if r.status_code == 200 else 0
    except requests.RequestException:
        latency_ms = 5000.0
        http_ok = 0

    now_ts = time.time()
    return {
        "timestamp_utc": datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat(),
        "epoch_sec": round(now_ts, 3),
        "run_id": run_id,
        "container_name": container_name,
        "mem_working_set_mb": round(mem_ws / (1024 * 1024), 3),
        "cpu_cores_rate": round(cpu_rate, 5),
        "cpu_throttled_rate": round(cpu_throttled, 5),
        "net_rx_kbps": round(net_rx / 1024.0, 3),
        "net_tx_kbps": round(net_tx / 1024.0, 3),
        "health_latency_ms": round(latency_ms, 2),
        "health_ok": http_ok,
        "label": label,
        "is_anomaly": 0 if label == "normal" else 1,
    }


def trigger_fault(mode: str):
    if mode == "memory_leak":
        requests.post(f"{APP_BASE_URL}/fault/memory", params={"mb": 20}, timeout=5)
    elif mode == "cpu_spike":
        for _ in range(4):
            try:
                requests.get(f"{APP_BASE_URL}/work", params={"n": 1500000}, timeout=2)
            except requests.RequestException:
                pass
    elif mode == "reset":
        try:
            requests.post(f"{APP_BASE_URL}/fault/reset", timeout=5)
        except requests.RequestException:
            pass


def run_experiment(out_dir: Path, container_name: str = "sample-api", interval_sec: float = 5.0):
    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rows = []

    phases = [
        ("normal", 30, None),
        ("memory_leak", 60, 15),
        ("normal", 25, "reset"),
        ("cpu_spike", 45, 10),
        ("normal", 25, "reset"),
    ]

    print(f"[{run_id}] Starting labeled telemetry collection for '{container_name}'...")
    for phase_label, duration, fault_cfg in phases:
        print(f"  -> Phase: {phase_label} ({duration}s)")
        if fault_cfg == "reset":
            trigger_fault("reset")

        phase_start = time.monotonic()
        last_fault = time.monotonic() - 999

        while (time.monotonic() - phase_start) < duration:
            if isinstance(fault_cfg, int) and (time.monotonic() - last_fault) >= fault_cfg:
                trigger_fault(phase_label)
                last_fault = time.monotonic()

            snap = sample_snapshot(container_name=container_name, label=phase_label, run_id=run_id)
            rows.append(snap)
            print(
                f"     ts={snap['epoch_sec']} | label={phase_label:11s} | "
                f"mem={snap['mem_working_set_mb']:6.1f}MB | cpu={snap['cpu_cores_rate']:.4f} | "
                f"lat={snap['health_latency_ms']:.1f}ms"
            )
            time.sleep(interval_sec)

    trigger_fault("reset")
    df = pd.DataFrame(rows)
    csv_path = out_dir / f"container_telemetry_{run_id}.csv"
    meta_path = out_dir / f"container_telemetry_{run_id}_metadata.json"

    df.to_csv(csv_path, index=False)
    metadata = {
        "run_id": run_id,
        "container_name": container_name,
        "total_rows": len(df),
        "label_counts": df["label"].value_counts().to_dict(),
        "columns": list(df.columns),
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    meta_path.write_text(json.dumps(metadata, indent=2))
    print(f"\nSaved dataset to: {csv_path}")
    print(f"Saved metadata to: {meta_path}")


def main():
    parser = argparse.ArgumentParser(description="Collect labeled container telemetry for AIOps.")
    parser.add_argument("--container", default="sample-api")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--out-dir", default="data/datasets")
    args = parser.parse_args()
    run_experiment(Path(args.out_dir), container_name=args.container, interval_sec=args.interval)


if __name__ == "__main__":
    main()
