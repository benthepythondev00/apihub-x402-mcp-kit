import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / "examples" / "sample-response.json").read_text(encoding="utf-8"))

REQUIRED_FILES = [
    "README.md",
    "LICENSE",
    "server.py",
    "server.json",
    "mcp.json",
    "glama.json",
    "llms.txt",
    "SECURITY.md",
    "CHANGELOG.md",
    "examples/curl.sh",
    "examples/cli-call.sh",
    "examples/request-zumper-rentals.json",
    "examples/sample-response.json",
    "x402/package.json",
    "x402/pay-and-call.mjs",
    "tests/test_bundle.py",
    "tests/test_x402_flow.mjs",
    ".github/workflows/ci.yml",
]


def iter_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", "node_modules", "__pycache__"} for part in path.parts):
            continue
        if path.suffix == ".pyc":
            continue
        yield path


class BundleTests(unittest.TestCase):
    def test_required_files_exist(self):
        missing = [rel for rel in REQUIRED_FILES if not (ROOT / rel).is_file()]
        self.assertEqual(missing, [])

    def test_readme_claims_and_hygiene(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in (
            "APIHub x402 MCP Kit",
            "zumper-rental-scraper",
            "@x402/fetch",
            "@apihubio/cli@0.6.0",
            "server.json",
            "20 free calls",
            "sample-response.json",
            "https://apihub.io/marketplace/real-estate-listings-data",
            "https://listingrail.com/apihub/",
        ):
            self.assertIn(needle, text)
        self.assertNotIn("github.io", text.lower())
        self.assertNotIn("\u2014", text)
        self.assertNotIn("\u2013", text)

    def test_no_secrets_or_retired_hosts(self):
        patterns = [
            re.compile(r"ahk_[A-Za-z0-9_-]{20,}"),
            re.compile(r"sk_live_[A-Za-z0-9]+"),
            re.compile(r"whsec_[A-Za-z0-9]+"),
            re.compile(r"BEGIN (?:RSA |EC )?PRIVATE KEY"),
            re.compile(r"0x[0-9a-fA-F]{64}"),
            re.compile(r"/home/paseo/\.secrets"),
        ]
        for path in iter_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            rel = path.relative_to(ROOT).as_posix()
            if not rel.startswith("tests/"):
                self.assertNotIn("github.io", text.lower(), rel)
            if rel.startswith("examples/sample-response.json"):
                continue
            for pattern in patterns:
                self.assertIsNone(pattern.search(text), f"{rel} matched {pattern.pattern}")
            self.assertNotIn("\u2014", text, rel)
            self.assertNotIn("\u2013", text, rel)

    def test_server_json_manifest(self):
        manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["$schema"], "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json")
        self.assertEqual(manifest["name"], "io.github.benthepythondev00/apihub-x402-mcp-kit")
        self.assertRegex(manifest["name"], r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$")
        self.assertLessEqual(len(manifest["description"]), 100)
        self.assertLessEqual(len(manifest["title"]), 100)
        self.assertTrue(manifest["icons"])
        self.assertEqual(manifest["repository"]["source"], "github")
        tools = manifest["_meta"]["io.modelcontextprotocol.registry/publisher-provided"]["tools"]
        self.assertEqual(tools, ["search_rental_listings", "search_homes_for_sale", "search_airbnb_stays"])

    def test_client_manifest(self):
        mcp = json.loads((ROOT / "mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(mcp["$schema"], "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json")
        server = mcp["mcpServers"]["apihub-x402"]
        self.assertEqual(server["type"], "stdio")
        self.assertEqual(server["command"], "python3")
        glama = json.loads((ROOT / "glama.json").read_text(encoding="utf-8"))
        self.assertEqual(glama["$schema"], "https://glama.ai/mcp/schemas/server.json")

    def test_sample_response_shape(self):
        self.assertIsInstance(SAMPLE, list)
        self.assertEqual(len(SAMPLE), 2)
        for row in SAMPLE:
            for key in ("listing_id", "url", "name", "address", "price_min", "price_max", "city", "state"):
                self.assertIn(key, row)
            self.assertTrue(str(row["url"]).startswith("https://www.zumper.com/"))

    def test_shell_and_python_syntax(self):
        for path in iter_files():
            if path.suffix == ".py":
                compile(path.read_text(encoding="utf-8"), str(path), "exec")
            elif path.suffix == ".sh":
                proc = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_dry_run_examples(self):
        curl = subprocess.run(["bash", "examples/curl.sh", "--dry-run"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(curl.returncode, 0, curl.stderr)
        self.assertIn("zumper-rental-scraper", curl.stdout)
        cli = subprocess.run(["bash", "examples/cli-call.sh", "--dry-run"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertIn("@apihubio/cli@0.6.0", cli.stdout)
        node = shutil.which("node")
        if node:
            x402 = subprocess.run([node, "x402/pay-and-call.mjs", "--dry-run"], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(x402.returncode, 0, x402.stderr)
            plan = json.loads(x402.stdout)
            self.assertEqual(plan["mode"], "dry-run")
            self.assertEqual(plan["amountMicrodollars"], 5000000)
            self.assertIn("zumper-rental-scraper", plan["listingUrl"])

    def test_mcp_server_offline(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                calls.append((self.path, self.headers.get("Authorization"), body))
                raw = json.dumps(SAMPLE).encode("utf-8")
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = dict(os.environ)
            env["APIHUB_PROXY_BASE"] = f"http://127.0.0.1:{server.server_address[1]}"
            env["APIHUB_API_KEY"] = "ahk_test_dummy_key"
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_rental_listings", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "search_rental_listings", "arguments": {"unknown": 1}}},
            ]
            payload = "\n".join(json.dumps(item) for item in requests) + "\n"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "server.py")],
                input=payload,
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            responses = {item["id"]: item for item in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
            self.assertEqual(responses[1]["result"]["serverInfo"]["name"], "apihub-x402-mcp-kit")
            names = [tool["name"] for tool in responses[2]["result"]["tools"]]
            self.assertEqual(names, ["search_rental_listings", "search_homes_for_sale", "search_airbnb_stays"])
            result = responses[3]["result"]
            self.assertFalse(result["isError"])
            self.assertEqual(json.loads(result["content"][0]["text"]), SAMPLE)
            self.assertEqual(responses[4]["error"]["code"], -32602)
            self.assertEqual(len(calls), 1)
            path, auth, body = calls[0]
            self.assertEqual(path, "/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items")
            self.assertEqual(auth, "Bearer ahk_test_dummy_key")
            self.assertEqual(body, {"locations": ["austin-tx"], "maxListings": 2, "includePhotos": False})
        finally:
            server.shutdown()
            server.server_close()

    def test_mcp_server_requires_key(self):
        env = {k: v for k, v in os.environ.items() if k != "APIHUB_API_KEY"}
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "search_homes_for_sale", "arguments": {}}}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "server.py")],
            input=json.dumps(msg) + "\n",
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        response = json.loads(proc.stdout.strip())
        self.assertTrue(response["result"]["isError"])
        payload = json.loads(response["result"]["content"][0]["text"])
        self.assertIn("APIHUB_API_KEY", payload["error"])


if __name__ == "__main__":
    unittest.main()
