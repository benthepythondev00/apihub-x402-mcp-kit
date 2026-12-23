// Offline end-to-end test of x402/pay-and-call.mjs against a local x402 v1 mock.
// Mirrors APIHub's live behavior: /v1/credits/purchase reads PAYMENT-SIGNATURE.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const sample = JSON.parse(fs.readFileSync(path.join(root, "examples", "sample-response.json"), "utf8"));
const state = { challenge: 0, paid: 0, listing: 0, headerValue: "" };

const server = http.createServer((req, res) => {
  let raw = "";
  req.on("data", (chunk) => {
    raw += chunk;
  });
  req.on("end", () => {
    if (req.method === "POST" && req.url === "/v1/credits/purchase") {
      const signature = req.headers["payment-signature"];
      if (!signature) {
        state.challenge += 1;
        const challenge = {
          x402Version: 1,
          accepts: [
            {
              scheme: "exact",
              network: "base",
              maxAmountRequired: "5000000",
              resource: `http://127.0.0.1:${server.address().port}/v1/credits/purchase`,
              description: "Purchase 5000000 microdollars ($5.00) in API credits",
              mimeType: "application/json",
              outputSchema: {},
              asset: "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
              payTo: "0xB06fc413F774196c29Cb1Bb30942aaA33D27319B",
              maxTimeoutSeconds: 300,
              extra: { name: "USD Coin", version: "2" },
            },
          ],
        };
        res.writeHead(402, {
          "Content-Type": "application/json",
          "PAYMENT-REQUIRED": Buffer.from(JSON.stringify(challenge)).toString("base64"),
        });
        res.end(JSON.stringify({ ...challenge, status: 402, title: "Payment Required", price: "$5.00" }));
        return;
      }
      const payload = JSON.parse(Buffer.from(signature, "base64").toString("utf8"));
      const authorization = payload.payload?.authorization || {};
      if (
        payload.x402Version !== 1 ||
        payload.scheme !== "exact" ||
        payload.network !== "base" ||
        authorization.value !== "5000000" ||
        !String(payload.payload?.signature || "").startsWith("0x")
      ) {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: false, error: { code: "PAYMENT_INVALID", message: "Bad x402 payload" } }));
        return;
      }
      state.paid += 1;
      state.headerValue = signature.slice(0, 24);
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: true, data: { balance_microdollars: 5000000, credited_microdollars: 5000000 } }));
      return;
    }
    if (req.method === "POST" && req.url === "/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items") {
      if (req.headers.authorization !== "Bearer ahk_test_key") {
        res.writeHead(401, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: false, error: { code: "UNAUTHORIZED" } }));
        return;
      }
      state.listing += 1;
      res.writeHead(201, {
        "Content-Type": "application/json",
        "x-apihub-payment-protocol": "credit",
        "x-apihub-free-tier-remaining": "20",
      });
      res.end(JSON.stringify(sample));
      return;
    }
    res.writeHead(404, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "not found" }));
  });
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const env = {
  ...process.env,
  APIHUB_API_BASE: base,
  APIHUB_PROXY_BASE: base,
  APIHUB_API_KEY: "ahk_test_key",
  EVM_PRIVATE_KEY: `0x${randomBytes(32).toString("hex")}`,
};

function run(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [path.join(root, "x402", "pay-and-call.mjs"), ...args], {
      cwd: root,
      env,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => {
      stdout += chunk;
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk;
    });
    child.on("error", reject);
    child.on("close", (code) => resolve({ code, stdout, stderr }));
  });
}

try {
  const result = await run(["--topup", "--amount", "5"]);
  if (result.code !== 0) {
    throw new Error(`script exited ${result.code}: ${result.stderr}`);
  }
  const rows = JSON.parse(result.stdout);
  if (JSON.stringify(rows) !== JSON.stringify(sample)) {
    throw new Error("listing rows did not match the sample response");
  }
  if (state.challenge !== 1 || state.paid !== 1 || state.listing !== 1) {
    throw new Error(`unexpected request counts: ${JSON.stringify(state)}`);
  }
  if (!result.stderr.includes("payment protocol: credit")) {
    throw new Error(`missing payment protocol output: ${result.stderr}`);
  }
  console.log(
    `x402 mock flow passed: 402 challenge -> PAYMENT-SIGNATURE -> credits -> ${rows.length} listing rows (header ${state.headerValue}...)`,
  );
} finally {
  server.close();
}
