import glob
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import classification_report, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split

FEATURE_COLS = [
    "mem_working_set_mb",
    "cpu_cores_rate",
    "cpu_throttled_rate",
    "net_rx_kbps",
    "net_tx_kbps",
    "health_latency_ms",
    "mem_delta_mb",
    "mem_roll_mean_mb",
    "cpu_roll_mean",
]


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_values("epoch_sec").reset_index(drop=True).copy()
    out["mem_delta_mb"] = out["mem_working_set_mb"].diff().fillna(0.0)
    out["mem_roll_mean_mb"] = out["mem_working_set_mb"].rolling(window=3, min_periods=1).mean()
    out["cpu_roll_mean"] = out["cpu_cores_rate"].rolling(window=3, min_periods=1).mean()
    return out


def latest_dataset_path(dataset_dir: Path) -> Path:
    files = sorted(glob.glob(str(dataset_dir / "container_telemetry_*.csv")))
    if not files:
        raise FileNotFoundError(f"No container_telemetry_*.csv found in {dataset_dir}")
    return Path(files[-1])


def main():
    csv_path = latest_dataset_path(Path("data/datasets"))
    print(f"Using dataset: {csv_path}")

    raw_df = pd.read_csv(csv_path)
    df = add_features(raw_df)
    X = df[FEATURE_COLS].fillna(0.0)
    y = df["is_anomaly"].astype(int)

    # 1. Unsupervised Isolation Forest on full run
    iso = IsolationForest(n_estimators=150, contamination=0.25, random_state=42)
    iso_pred = np.where(iso.fit_predict(X) == -1, 1, 0)
    print("\n--- Isolation Forest (Unsupervised) vs Ground-Truth is_anomaly ---")
    print(f"Precision: {precision_score(y, iso_pred, zero_division=0):.3f} | "
          f"Recall: {recall_score(y, iso_pred, zero_division=0):.3f} | "
          f"F1: {f1_score(y, iso_pred, zero_division=0):.3f}")

    # 2. Supervised Random Forest baseline on stratified split (if both classes present)
    if y.nunique() == 2 and len(df) >= 20:
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.3, random_state=42, stratify=y
        )
        rf = RandomForestClassifier(n_estimators=150, random_state=42)
        rf.fit(X_train, y_train)
        rf_pred = rf.predict(X_test)
        print("\n--- Random Forest (Supervised Holdout) ---")
        print(classification_report(y_test, rf_pred, digits=3, zero_division=0))

        model_out = Path("ml/model.joblib")
        joblib.dump({"model": rf, "features": FEATURE_COLS}, model_out)
        print(f"Saved trained model bundle to: {model_out}")
    else:
        print("Need at least 20 rows across both normal and anomaly classes for supervised split.")


if __name__ == "__main__":
    main()
