#!/usr/bin/env node
// Pay APIHub credits through the live x402 v1 challenge, then call the listing.
// Usage:
//   node pay-and-call.mjs --dry-run
//   APIHUB_API_KEY=ahk_... EVM_PRIVATE_KEY=0x... node pay-and-call.mjs
//   APIHUB_API_KEY=ahk_... EVM_PRIVATE_KEY=0x... node pay-and-call.mjs --topup --amount 5
import process from "node:process";

const APIHUB_API_BASE = process.env.APIHUB_API_BASE || "https://api.apihub.io";
const APIHUB_PROXY_BASE = process.env.APIHUB_PROXY_BASE || "https://proxy.apihub.io";
const LISTING_PATH =
  "/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items";
const EXAMPLE_BODY = { locations: ["austin-tx"], maxListings: 2, includePhotos: false };
const MIN_TOPUP_USD = 5;

function usage() {
  console.error(
    "Usage: node pay-and-call.mjs [--dry-run] [--topup] [--amount <usd>=5]\n" +
      "  APIHUB_API_KEY   APIHub key (ahk_...), required for live calls\n" +
      "  EVM_PRIVATE_KEY  Base wallet key, required for live calls\n" +
      "  --topup          Buy credits through POST /v1/credits/purchase before the listing call\n" +
      "  --dry-run        Print the request plan without network calls or keys",
  );
}

let dryRun = false;
let topup = false;
let amount = MIN_TOPUP_USD;
const args = process.argv.slice(2);
for (let i = 0; i < args.length; i += 1) {
  const arg = args[i];
  if (arg === "--dry-run") dryRun = true;
  else if (arg === "--topup") topup = true;
  else if (arg === "--help" || arg === "-h") {
    usage();
    process.exit(0);
  } else if (arg === "--amount" || arg.startsWith("--amount=")) {
    const raw = arg === "--amount" ? args[++i] : arg.slice("--amount=".length);
    amount = Number(raw);
  } else {
    console.error(`Unknown option: ${arg}`);
    usage();
    process.exit(2);
  }
}

if (!Number.isInteger(amount) || amount < MIN_TOPUP_USD) {
  console.error(`--amount must be an integer USD amount of at least ${MIN_TOPUP_USD}`);
  process.exit(2);
}

const purchaseUrl = `${APIHUB_API_BASE}/v1/credits/purchase`;
const listingUrl = `${APIHUB_PROXY_BASE}${LISTING_PATH}`;

if (dryRun) {
  console.log(
    JSON.stringify(
      {
        mode: "dry-run",
        topup,
        amountMicrodollars: amount * 1000000,
        purchaseUrl,
        listingUrl,
        listingBody: EXAMPLE_BODY,
        note: "Set APIHUB_API_KEY and EVM_PRIVATE_KEY for a live run. No network calls or payments happen in dry-run mode.",
      },
      null,
      2,
    ),
  );
  process.exit(0);
}

const apiKey = (process.env.APIHUB_API_KEY || "").trim();
const privateKey = (process.env.EVM_PRIVATE_KEY || "").trim();
if (!apiKey) {
  console.error("Set APIHUB_API_KEY to your APIHub key from https://apihub.io/login?role=agent");
  process.exit(2);
}
if (!privateKey) {
  console.error("Set EVM_PRIVATE_KEY to a Base wallet key. The 20 free calls per month need no payment, but the @x402/fetch wrapper needs a signer.");
  process.exit(2);
}

const { wrapFetchWithPaymentFromConfig } = await import("@x402/fetch");
const { ExactEvmSchemeV1 } = await import("@x402/evm/v1");
const { privateKeyToAccount } = await import("viem/accounts");

const account = privateKeyToAccount(privateKey);
// APIHub parses the x402 v1 payment from the PAYMENT-SIGNATURE header. @x402/fetch
// 2.35.0 emits X-PAYMENT for v1 payloads, so this shim mirrors the header value.
function apiHubFetch(input, init) {
  const request = new Request(input, init);
  const legacy = request.headers.get("X-PAYMENT");
  if (legacy && !request.headers.get("PAYMENT-SIGNATURE")) {
    const headers = new Headers(request.headers);
    headers.set("PAYMENT-SIGNATURE", legacy);
    return fetch(new Request(request, { headers }));
  }
  return fetch(request);
}

const payFetch = wrapFetchWithPaymentFromConfig(apiHubFetch, {
  spendControls: { maxAmountPerPayment: `$${amount}` },
  schemes: [{ network: "base", client: new ExactEvmSchemeV1(account), x402Version: 1 }],
});

function explainChallenge(text) {
  try {
    const parsed = JSON.parse(text);
    const accepts = parsed.accepts || [];
    if (accepts.length) {
      const requirement = accepts[0];
      return `x402 challenge: ${requirement.maxAmountRequired} atomic USDC on ${requirement.network} to ${requirement.payTo}. The wallet ${account.address} did not settle the payment. Fund it with USDC on Base and retry.`;
    }
  } catch {
    // fall through to the generic message
  }
  return `x402 payment did not complete. Server response: ${text.slice(0, 300)}`;
}

if (topup) {
  const purchase = await payFetch(purchaseUrl, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ amount_microdollars: amount * 1000000 }),
  });
  const purchaseText = await purchase.text();
  if (!purchase.ok) {
    let errorCode = "";
    try {
      errorCode = JSON.parse(purchaseText)?.error?.code || "";
    } catch {
      errorCode = "";
    }
    if (errorCode === "PAYMENT_INVALID") {
      console.error(
        `APIHub parsed the signed x402 payment and answered HTTP ${purchase.status} PAYMENT_INVALID: ${purchaseText.slice(0, 300)}. Fund wallet ${account.address} with USDC on Base and retry.`,
      );
    } else {
      console.error(`Credit purchase failed with HTTP ${purchase.status}. ${explainChallenge(purchaseText)}`);
    }
    process.exit(2);
  }
  console.error(`Credit purchase accepted: ${purchaseText.slice(0, 300)}`);
}

let response;
try {
  response = await payFetch(listingUrl, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
      "User-Agent": "apihub-x402-mcp-kit/1.0",
    },
    body: JSON.stringify(EXAMPLE_BODY),
  });
} catch (error) {
  const detail = error instanceof Error ? error.message : String(error);
  if (detail.includes("Invalid payment required response")) {
    console.error(
      "APIHub proxy answered HTTP 402 with INSUFFICIENT_CREDITS JSON and no x402 PAYMENT-REQUIRED header, so @x402/fetch could not parse a challenge. Run with --topup (needs USDC on Base in the wallet) or run: npx @apihubio/cli topup 10",
    );
  } else {
    console.error(`Listing call failed: ${detail}`);
  }
  process.exit(2);
}

const text = await response.text();
if (!response.ok) {
  console.error(`Listing call returned HTTP ${response.status}. ${explainChallenge(text)}`);
  process.exit(2);
}

let rows;
try {
  rows = JSON.parse(text);
} catch {
  console.error(`APIHub returned non-JSON: ${text.slice(0, 300)}`);
  process.exit(2);
}
if (!Array.isArray(rows)) {
  console.error(`Expected a JSON array of rows, got: ${text.slice(0, 300)}`);
  process.exit(2);
}

const protocol = response.headers.get("x-apihub-payment-protocol") || "unknown";
const remaining = response.headers.get("x-apihub-free-tier-remaining");
console.error(
  `${rows.length} row(s) returned, payment protocol: ${protocol}${remaining === null ? "" : `, free-tier remaining: ${remaining}`}`,
);
console.log(JSON.stringify(rows, null, 2));
