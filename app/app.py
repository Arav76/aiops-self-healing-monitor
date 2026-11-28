import os
import time
from flask import Flask, jsonify, request

app = Flask(__name__)
LEAK_BUFFER = []


@app.get("/health")
def health():
    return jsonify({"status": "ok", "ts": time.time()}), 200


@app.get("/work")
def work():
    iterations = int(request.args.get("n", 50000))
    total = sum(i * i for i in range(iterations))
    return jsonify({"status": "completed", "checksum": total % 100000}), 200


@app.post("/fault/memory")
def fault_memory():
    mb = int(request.args.get("mb", 25))
    for _ in range(mb):
        LEAK_BUFFER.append("x" * (1024 * 1024))
    return jsonify({"allocated_mb_approx": len(LEAK_BUFFER)}), 200


@app.post("/fault/reset")
def fault_reset():
    LEAK_BUFFER.clear()
    return jsonify({"allocated_mb_approx": 0}), 200


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    app.run(host="0.0.0.0", port=port)
cat << 'EOF' > app/Dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
EXPOSE 8000

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "app:app"]
