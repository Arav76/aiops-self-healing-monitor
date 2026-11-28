# Labeled Multi-Metric Container Telemetry and Fault-Injection Dataset

## Summary
Time-series container and health telemetry captured from a resource-capped containerized microservice (`sample-api`, 256 MB memory cap, 0.50 CPU cap) monitored by cAdvisor and Prometheus across controlled normal operation and fault-injection phases (`memory_leak`, `cpu_spike`).

## Schema
- `timestamp_utc`, `epoch_sec`, `run_id`, `container_name`
- `mem_working_set_mb`, `cpu_cores_rate`, `cpu_throttled_rate`, `net_rx_kbps`, `net_tx_kbps`
- `health_latency_ms`, `health_ok`, `label`, `is_anomaly`
