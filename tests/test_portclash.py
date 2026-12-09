import os, tempfile, unittest
from portclash.core import analyze
from portclash.cli import main

def mk(files):
    r = tempfile.mkdtemp()
    for k, v in files.items():
        p = os.path.join(r, k); os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(v)
    return r

COMPOSE = "services:\n  web:\n    image: x\n    ports:\n      - \"8080:3000\"\n  api:\n    image: y\n    ports:\n      - 8080:5000\n"

class T(unittest.TestCase):
    def rules(self, r): return [f["rule"] for f in analyze(r)[1]]
    def test_collision(self):
        self.assertIn("host-collision", self.rules(mk({"docker-compose.yml": COMPOSE})))
    def test_no_collision(self):
        c = COMPOSE.replace("8080:5000", "8081:5000")
        self.assertNotIn("host-collision", self.rules(mk({"docker-compose.yml": c})))
    def test_mismatch(self):
        r = mk({"app/Dockerfile": "FROM x\nEXPOSE 3000\n", "app/server.js": "app.listen(4000)\n"})
        self.assertIn("port-mismatch", self.rules(r))
    def test_match_ok(self):
        r = mk({"app/Dockerfile": "FROM x\nEXPOSE 3000\n", "app/server.js": "app.listen(3000)\n"})
        self.assertNotIn("port-mismatch", self.rules(r))
    def test_env_mismatch(self):
        r = mk({"s/Dockerfile": "EXPOSE 80/tcp\n", "s/.env": "PORT=9000\n"})
        self.assertIn("port-mismatch", self.rules(r))
    def test_privileged(self):
        r = mk({"docker-compose.yml": "services:\n  w:\n    ports:\n      - \"80:80\"\n"})
        self.assertIn("privileged-port", self.rules(r))
    def test_expose_unmapped(self):
        r = mk({"Dockerfile": "EXPOSE 3000\n", "docker-compose.yml": "services:\n  w:\n    ports:\n      - \"8000:9000\"\n"})
        self.assertIn("expose-unmapped", self.rules(r))
    def test_ip_binding(self):
        r = mk({"docker-compose.yml": "services:\n  a:\n    ports:\n      - \"127.0.0.1:7000:80\"\n  b:\n    ports:\n      - \"7000:81\"\n"})
        self.assertIn("host-collision", self.rules(r))
    def test_k8s_nodeport(self):
        r = mk({"k8s/a.yaml": "  - nodePort: 30000\n", "k8s/b.yaml": "  - nodePort: 30000\n"})
        self.assertIn("host-collision", self.rules(r))
    def test_skip_node_modules(self):
        r = mk({"node_modules/x/a.js": "s.listen(4000)\n", "Dockerfile": "EXPOSE 3000\n"})
        self.assertEqual(self.rules(r), [])
    def test_cli_fail_on(self):
        r = mk({"docker-compose.yml": COMPOSE})
        self.assertEqual(main([r, "--fail-on", "error"]), 1)
        self.assertEqual(main([r]), 0)
    def test_cli_json(self):
        self.assertEqual(main([mk({"a.txt": "x"}), "--format", "json"]), 0)

if __name__ == "__main__": unittest.main()
