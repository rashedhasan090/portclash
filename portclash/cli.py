import argparse, json, sys
from .core import analyze
from dataclasses import asdict
RANK = {"info": 0, "warn": 1, "error": 2}

def main(argv=None):
    ap = argparse.ArgumentParser(prog="portclash", description="Find port collisions and mismatches across compose, Dockerfile, .env, k8s and code.")
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--fail-on", choices=["info", "warn", "error"], default=None)
    a = ap.parse_args(argv)
    decls, fs = analyze(a.path)
    if a.format == "json":
        print(json.dumps({"declarations": len(decls), "findings": fs}, indent=2))
    else:
        print(f"{len(decls)} port declarations, {len(fs)} findings")
        for f in fs:
            print(f"[{f['severity']}] {f['rule']}: {f['message']}")
            for w in f["where"]: print(f"    {w}")
    if a.fail_on and any(RANK[f["severity"]] >= RANK[a.fail_on] for f in fs):
        return 1
    return 0
