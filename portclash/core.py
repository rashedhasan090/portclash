"""portclash: find port declarations across a repo and report disagreements.

A port is declared in many places (compose, Dockerfile EXPOSE, .env, k8s,
package scripts, source code, README). portclash groups them per service and
flags host-port collisions and container/target mismatches.
"""
import os, re, json
from dataclasses import dataclass, asdict

SKIP = {".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build"}

@dataclass
class Decl:
    kind: str      # host | container | expose | env | listen | k8s
    port: int
    file: str
    line: int
    service: str   # directory-scoped service name or ""

def _ok(p):
    return 1 <= p <= 65535

def _service_of(path, root):
    d = os.path.dirname(os.path.relpath(path, root))
    return d or "."

PORT_MAP = re.compile(r"^\s*-\s*[\"']?(?:(?:\d{1,3}(?:\.\d{1,3}){3}|\[[^\]]+\]):)?(?:(\d{1,5})(?:-\d+)?:)?(\d{1,5})(?:-\d+)?(?:/(?:tcp|udp))?[\"']?\s*$")
SVC_KEY = re.compile(r"^(\s{2,4})([A-Za-z0-9_.-]+):\s*$")

def scan_compose(path, root):
    out = []
    in_ports = False; indent = 0; svc = ""
    in_services = False
    for i, line in enumerate(open(path, errors="replace"), 1):
        if re.match(r"^services:\s*$", line): in_services = True; continue
        if re.match(r"^\S", line) and not line.startswith("#"): in_services = False
        m = SVC_KEY.match(line)
        if in_services and m and len(m.group(1)) <= 4 and m.group(2) != "ports":
            svc = m.group(2); in_ports = False; continue
        if re.match(r"^\s+ports:\s*$", line): in_ports = True; indent = len(line) - len(line.lstrip()); continue
        if in_ports:
            if line.strip() and not line.strip().startswith("#") and (len(line) - len(line.lstrip())) <= indent and not line.lstrip().startswith("-"):
                in_ports = False; continue
            m = PORT_MAP.match(line)
            if m:
                host, cont = m.group(1), m.group(2)
                if host and _ok(int(host)): out.append(Decl("host", int(host), path, i, svc))
                if _ok(int(cont)): out.append(Decl("container", int(cont), path, i, svc))
    return out

def scan_dockerfile(path, root):
    out = []
    for i, line in enumerate(open(path, errors="replace"), 1):
        m = re.match(r"^\s*EXPOSE\s+(.+)$", line, re.I)
        if m:
            for t in m.group(1).split():
                n = re.match(r"(\d{1,5})", t)
                if n and _ok(int(n.group(1))): out.append(Decl("expose", int(n.group(1)), path, i, _service_of(path, root)))
    return out

def scan_env(path, root):
    out = []
    for i, line in enumerate(open(path, errors="replace"), 1):
        m = re.match(r"^\s*(?:export\s+)?([A-Z0-9_]*PORT)\s*=\s*[\"']?(\d{1,5})[\"']?\s*(#.*)?$", line)
        if m and _ok(int(m.group(2))): out.append(Decl("env", int(m.group(2)), path, i, _service_of(path, root)))
    return out

LISTEN = [
    re.compile(r"\.listen\(\s*(\d{2,5})\b"),
    re.compile(r"\bport\s*=\s*(\d{2,5})\b"),
    re.compile(r"--port[= ]+(\d{2,5})\b"),
    re.compile(r"\bPORT\s*(?:\|\||\?\?|:-)\s*[\"']?(\d{2,5})"),
    re.compile(r"\bgetenv\(\s*[\"']\w*PORT[\"']\s*,\s*[\"']?(\d{2,5})"),
    re.compile(r"\bhost=[^,)]+,\s*port=(\d{2,5})"),
    re.compile(r"\blocalhost:(\d{2,5})\b"),
]
def scan_code(path, root):
    out = []
    for i, line in enumerate(open(path, errors="replace"), 1):
        if len(line) > 400: continue
        for rx in LISTEN:
            m = rx.search(line)
            if m and _ok(int(m.group(1))) and int(m.group(1)) >= 80:
                out.append(Decl("listen", int(m.group(1)), path, i, _service_of(path, root))); break
    return out

def scan_k8s(path, root):
    out = []
    for i, line in enumerate(open(path, errors="replace"), 1):
        m = re.match(r"^\s*-?\s*(containerPort|targetPort|nodePort)\s*:\s*(\d{1,5})\s*$", line)
        if m and _ok(int(m.group(2))):
            kind = "host" if m.group(1) == "nodePort" else "container"
            out.append(Decl(kind, int(m.group(2)), path, i, _service_of(path, root)))
    return out

CODE_EXT = {".py", ".js", ".ts", ".mjs", ".go", ".rb", ".java", ".rs", ".sh", ".json"}

def collect(root):
    decls = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP]
        for f in fn:
            p = os.path.join(dp, f); low = f.lower()
            try:
                if re.match(r"(docker-)?compose.*\.ya?ml$", low): decls += scan_compose(p, root)
                elif low == "dockerfile" or low.startswith("dockerfile."): decls += scan_dockerfile(p, root)
                elif low == ".env" or low.startswith(".env.") or low.endswith(".env"): decls += scan_env(p, root)
                elif low.endswith((".yaml", ".yml")) and ("k8s" in p or "deploy" in p or "manifest" in p): decls += scan_k8s(p, root)
                elif os.path.splitext(low)[1] in CODE_EXT and os.path.getsize(p) < 300000 and "test" not in low:
                    decls += scan_code(p, root)
            except OSError:
                pass
    return decls

def analyze(root):
    decls = collect(root)
    findings = []
    # 1. host port claimed by more than one distinct service/file location
    hosts = {}
    for d in decls:
        if d.kind == "host":
            hosts.setdefault(d.port, []).append(d)
    for port, ds in sorted(hosts.items()):
        keys = {(x.file, x.service) for x in ds}
        if len(keys) > 1:
            findings.append({"rule": "host-collision", "port": port, "severity": "error",
                "message": f"host port {port} is published by {len(keys)} different services",
                "where": [f"{os.path.relpath(x.file, root)}:{x.line} ({x.service})" for x in ds]})
    # 2. per-directory service: listening/env port not matching exposed/container port
    by_svc = {}
    for d in decls:
        by_svc.setdefault(d.service, []).append(d)
    for svc, ds in by_svc.items():
        expose = {d.port for d in ds if d.kind in ("expose", "container")}
        runtime = [d for d in ds if d.kind in ("listen", "env")]
        if expose and runtime:
            for r in runtime:
                if r.port not in expose:
                    findings.append({"rule": "port-mismatch", "port": r.port, "severity": "warn",
                        "message": f"{r.kind} port {r.port} in '{svc}' is not in its exposed/container ports {sorted(expose)}",
                        "where": [f"{os.path.relpath(r.file, root)}:{r.line}"]})
    # 3. dockerfile EXPOSE never mapped in a compose in same dir
    for svc, ds in by_svc.items():
        ex = [d for d in ds if d.kind == "expose"]
        cont = {d.port for d in ds if d.kind == "container"}
        if ex and cont:
            for e in ex:
                if e.port not in cont:
                    findings.append({"rule": "expose-unmapped", "port": e.port, "severity": "info",
                        "message": f"Dockerfile EXPOSE {e.port} has no matching container port mapping {sorted(cont)}",
                        "where": [f"{os.path.relpath(e.file, root)}:{e.line}"]})
    # 4. privileged host ports
    for d in decls:
        if d.kind == "host" and d.port < 1024:
            findings.append({"rule": "privileged-port", "port": d.port, "severity": "info",
                "message": f"host port {d.port} is privileged (<1024)",
                "where": [f"{os.path.relpath(d.file, root)}:{d.line}"]})
    return decls, findings
