# Predictive AIOps Framework for Automated Anomaly Detection and Self-Healing in Containerized Microservices

## Overview
An end-to-end AIOps and self-healing prototype for containerized workloads. It monitors container and application telemetry via **cAdvisor** and **Prometheus**, collects labeled fault-injection datasets (`normal`, `memory_leak`, `cpu_spike`), trains anomaly detection models, and runs a guarded remediation controller with streak confirmation, cooldown timers, and JSONL audit logging.

## Project Structure
- `app/`: Zero-dependency Python HTTP service (`sample-api`) with `/health`, `/work`, `/fault/memory`, and `/fault/reset` endpoints plus `Dockerfile`.
- `infra/`: Docker Compose stack running `sample-api` (with resource caps), `cadvisor`, and `prometheus`.
- `collector/`: Fault-injection runner and time-series telemetry logger writing CSV + JSON metadata into `data/datasets/`.
- `ml/`: Feature engineering (`mem_delta_mb`, rolling memory/CPU means), `IsolationForest` + `RandomForestClassifier` evaluation, and saved `model.joblib` bundle.
- `healer/`: Guarded live self-healing controller (`self_healer.py`) with consecutive-trigger confirmation, cooldown enforcement, container reset/restart, and `data/healing_audit.jsonl`.

## Quickstart
1. Start stack from `infra/`: `docker compose up -d --build`
2. Collect dataset: `python collector/collect_dataset.py --interval 5 --out-dir data/datasets`
3. Train & evaluate: `python ml/train_eval.py`
4. Run self-healer: `python healer/self_healer.py --consecutive-triggers 2 --cooldown-sec 30`
