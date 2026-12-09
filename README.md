# portclash

Offline, stdlib-only Python CLI that finds port disagreements **across** the files that each declare a port: docker-compose, Dockerfile `EXPOSE`, `.env` `*PORT`, Kubernetes `containerPort`/`nodePort`, and listen calls in source code.

## What's novel
Port linters check one file. Real breakage comes from files disagreeing: two compose services publishing the same host port, a Dockerfile exposing 3000 while the server listens on 4000, a `.env` PORT that matches nothing exposed. portclash joins all declarations per service directory and reports:

- `host-collision` (error): one host port/nodePort claimed by different services (IP bindings ignored)
- `port-mismatch` (warn): code/env port not among the exposed/container ports of the same directory
- `expose-unmapped` (info): Dockerfile EXPOSE with no matching container mapping
- `privileged-port` (info): host port below 1024

## Install and run
```
git clone https://github.com/rashedhasan090/portclash && cd portclash
python3 -m portclash path/to/repo [--format json] [--fail-on error]
python3 -m unittest discover -s tests
```

## Demo
```
$ python3 -m portclash examples/demo
```
Reports host port 8080 collision and the 3000 vs 4000 mismatch in web/.

Heuristic, regex-based; no YAML parser needed. MIT licensed.
