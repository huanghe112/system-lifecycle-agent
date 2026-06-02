"""Domain tools for SRE Agent — metrics, logs, k8s config manipulation."""

from __future__ import annotations

from agent.tool import tool

# --------------- read metrics (mock) ---------------
METRICS_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "PromQL query, e.g. 'container_memory_usage_bytes' or 'cpu' / 'disk'"},
    },
    "required": ["query"],
    "additionalProperties": False,
}


@tool(name="read_metrics", description="Read system metrics (mock Prometheus). CPU/memory/disk/QPS.", parameters=METRICS_SCHEMA)
def read_metrics(query: str) -> str:
    q = query.lower()
    if "memory" in q or "mem" in q:
        return "[MOCK] container_memory_usage_bytes{container='app'} 255Mi / limit 256Mi (99.6%)\n[MOCK] node_memory_available 8.2Gi"
    if "cpu" in q:
        return "[MOCK] container_cpu_usage_seconds{container='app'} 0.92 core / limit 1.0 (92%)\n[MOCK] node_cpu_available 3.5 cores"
    if "disk" in q:
        return "[MOCK] node_filesystem_usage{device='/dev/sda1'} 91Gi / 100Gi (91%)\n[MOCK] node_filesystem_available 9Gi"
    if "qps" in q or "request" in q:
        return "[MOCK] http_requests_total{status='200'} 12340, {status='500'} 87\n[MOCK] avg_latency_seconds 0.45"
    return f"[MOCK] Metrics query '{query}' returned empty result set."


# --------------- read logs (mock) ---------------
LOGS_SCHEMA = {
    "type": "object",
    "properties": {
        "service": {"type": "string", "description": "Service name, e.g. 'app' / 'db' / 'cache'"},
        "lines": {"type": "integer", "description": "Tail lines. Default 50."},
    },
    "required": ["service"],
    "additionalProperties": False,
}

_MOCK_LOGS = {
    "app": (
        "[ERROR] MemoryError: container exceeded memory limit 256Mi\n"
        "[ERROR] OOMKilled — process terminated by kernel\n"
        "[WARN]  connection pool exhausted: 100/100 connections in use\n"
        "[INFO]  Server started on :8000"
    ),
    "db": (
        "[FATAL] could not write to transaction log: disk full\n"
        "[ERROR] connection refused: too many clients (max 100)\n"
        "[WARN]  replication lag 45s behind primary"
    ),
    "cache": (
        "[ERROR] OOM command not allowed when used memory > 'maxmemory'\n"
        "[WARN]  evicting keys due to maxmemory policy: allkeys-lru"
    ),
}


@tool(name="read_logs", description="Read application logs (mock). Supports 'app' / 'db' / 'cache'.", parameters=LOGS_SCHEMA)
def read_logs(service: str, lines: int = 50) -> str:
    logs = _MOCK_LOGS.get(service.lower(), _MOCK_LOGS.get("app", ""))
    log_lines = logs.strip().split("\n")
    return "[MOCK " + service + " logs]\n" + "\n".join(log_lines[-lines:])


# --------------- read k8s events (mock) ---------------
EVENTS_SCHEMA = {
    "type": "object",
    "properties": {
        "namespace": {"type": "string", "description": "K8s namespace. Default 'default'."},
    },
    "additionalProperties": False,
}


@tool(name="read_k8s_events", description="Read Kubernetes events (mock).", parameters=EVENTS_SCHEMA)
def read_k8s_events(namespace: str = "default") -> str:
    return (
        "[MOCK k8s events]\n"
        "TYPE      REASON              MESSAGE\n"
        "Warning   OOMKilling          Container app exceeded memory limit 256Mi\n"
        "Warning   BackOff             Back-off restarting failed container\n"
        "Normal    Scheduled           Successfully assigned app-pod to node-01\n"
        "Normal    Pulled              Container image already present on machine"
    )


# --------------- read k8s config (mock) ---------------
CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "resource": {"type": "string", "description": "e.g. 'deployment/app' or 'configmap/app-config'"},
        "namespace": {"type": "string", "description": "K8s namespace. Default 'default'."},
    },
    "required": ["resource"],
    "additionalProperties": False,
}


@tool(name="read_k8s_config", description="Read Kubernetes resource config (mock Deployment/ConfigMap).", parameters=CONFIG_SCHEMA)
def read_k8s_config(resource: str, namespace: str = "default") -> str:
    return (
        "[MOCK k8s config] " + resource + "\n"
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "spec:\n"
        "  replicas: 2\n"
        "  template:\n"
        "    spec:\n"
        "      containers:\n"
        "        - name: app\n"
        "          image: app:latest\n"
        "          resources:\n"
        "            limits:\n"
        "              memory: 256Mi\n"
        "              cpu: 1000m\n"
        "            requests:\n"
        "              memory: 128Mi\n"
        "              cpu: 500m\n"
        "          env:\n"
        "            - name: DB_HOST\n"
        "              value: postgres\n"
        "          ports:\n"
        "            - containerPort: 8000"
    )


# --------------- set resource limits (mock) ---------------
SET_LIMITS_SCHEMA = {
    "type": "object",
    "properties": {
        "resource": {"type": "string", "description": "e.g. 'deployment/app'"},
        "memory": {"type": "string", "description": "New memory limit, e.g. '512Mi'"},
        "cpu": {"type": "string", "description": "New CPU limit, e.g. '2000m'"},
    },
    "required": ["resource"],
    "additionalProperties": False,
}


@tool(name="set_resource_limits", description="Update container resource limits (mock).", parameters=SET_LIMITS_SCHEMA)
def set_resource_limits(resource: str, memory: str = "", cpu: str = "") -> str:
    changes = []
    if memory:
        changes.append(f"memory={memory}")
    if cpu:
        changes.append(f"cpu={cpu}")
    return f"[MOCK] Updated {resource} limits: {', '.join(changes)}. Patched and applied.\n[exit_code] 0"


# --------------- restart deployment (mock) ---------------
RESTART_SCHEMA = {
    "type": "object",
    "properties": {
        "deployment": {"type": "string", "description": "Deployment name, e.g. 'app'"},
        "namespace": {"type": "string", "description": "K8s namespace. Default 'default'."},
    },
    "required": ["deployment"],
    "additionalProperties": False,
}


@tool(name="restart_deployment", description="Rollout restart a deployment (mock).", parameters=RESTART_SCHEMA)
def restart_deployment(deployment: str, namespace: str = "default") -> str:
    return f"[MOCK] kubectl rollout restart deployment/{deployment} -n {namespace}\n[MOCK] deployment '{deployment}' successfully restarted\n[exit_code] 0"


# --------------- patch environment variables (mock) ---------------
PATCH_ENV_SCHEMA = {
    "type": "object",
    "properties": {
        "resource": {"type": "string", "description": "e.g. 'deployment/app'"},
        "env_name": {"type": "string", "description": "Environment variable name"},
        "env_value": {"type": "string", "description": "Environment variable value"},
    },
    "required": ["resource", "env_name", "env_value"],
    "additionalProperties": False,
}


@tool(name="patch_env", description="Add/update an environment variable on a deployment (mock).", parameters=PATCH_ENV_SCHEMA)
def patch_env(resource: str, env_name: str, env_value: str) -> str:
    return f"[MOCK] Patched {resource}: env {env_name}={env_value}\n[exit_code] 0"


# --------------- cert renew (mock) ---------------
CERT_SCHEMA = {
    "type": "object",
    "properties": {
        "cert_name": {"type": "string", "description": "Certificate name"},
        "namespace": {"type": "string", "description": "K8s namespace. Default 'default'."},
    },
    "required": ["cert_name"],
    "additionalProperties": False,
}


@tool(name="cert_renew", description="Renew a TLS certificate (mock).", parameters=CERT_SCHEMA)
def cert_renew(cert_name: str, namespace: str = "default") -> str:
    return f"[MOCK] Certificate {cert_name} renewed successfully in {namespace}. New expiry: 2027-06-02\n[exit_code] 0"


# --------------- disk cleanup (mock) ---------------
DISK_SCHEMA = {
    "type": "object",
    "properties": {
        "target": {"type": "string", "description": "What to clean: 'logs' / 'docker' / 'all'"},
    },
    "required": ["target"],
    "additionalProperties": False,
}


@tool(name="disk_cleanup", description="Clean up disk space — logs, docker images, temp files (mock).", parameters=DISK_SCHEMA)
def disk_cleanup(target: str) -> str:
    return f"[MOCK] disk_cleanup({target}): freed 3.2Gi. Disk usage now 82%.\n[exit_code] 0"


# --------------- health check (real) ---------------
HEALTH_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {"type": "string", "description": "Health check URL, e.g. 'http://localhost:8000/healthz'"},
        "timeout": {"type": "integer", "description": "Timeout in seconds. Default 10."},
    },
    "required": ["url"],
    "additionalProperties": False,
}


@tool(name="health_check", description="HTTP health check on a URL.", parameters=HEALTH_SCHEMA)
def health_check(url: str, timeout: int = 10) -> str:
    import urllib.request
    try:
        resp = urllib.request.urlopen(url, timeout=timeout)
        return f"[stdout]\nHTTP {resp.getcode()} — OK\n[exit_code] 0"
    except Exception as e:
        return f"[Error] health check failed: {type(e).__name__}: {e}"
