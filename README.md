# APIHub x402 MCP Kit: Working x402 Call Template and Real Estate Listings MCP Wrapper

[![CI](https://github.com/benthepythondev00/apihub-x402-mcp-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/benthepythondev00/apihub-x402-mcp-kit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

APIHub x402 MCP Kit is a small MIT repo that shows how to call one APIHub listing from curl, `@apihubio/cli`, `@x402/fetch` and a minimal MCP server. It wraps the [APIHub Real Estate Listings API](https://apihub.io/marketplace/real-estate-listings-data) (Zillow, Zumper and Airbnb endpoints), which includes 20 free calls per month per agent, and ships a real sample response so you can inspect the output before paying.

| File | What it does |
| --- | --- |
| [`examples/curl.sh`](examples/curl.sh) | Runnable curl call to Zumper rental listings with `--dry-run` |
| [`x402/pay-and-call.mjs`](x402/pay-and-call.mjs) | Runnable `@x402/fetch` example: optional $5 credit top-up through APIHub's x402 v1 challenge, then the listing call |
| [`examples/cli-call.sh`](examples/cli-call.sh) | Runnable `@apihubio/cli@0.6.0` call with `--dry-run` |
| [`server.py`](server.py) | Minimal stdio MCP server exposing 3 tools over the listing |
| [`server.json`](server.json) | Official MCP Registry manifest for the server |
| [`examples/sample-response.json`](examples/sample-response.json) | Real 2-row Zumper response captured on 2026-12-23 with a free-tier key |
| [`llms.txt`](llms.txt) | Short machine-readable map of the repo and live listing |

Live listing: https://apihub.io/marketplace/real-estate-listings-data

Docs and the full APIHub catalogue: https://listingrail.com/apihub/

Hosted MCP for the full 16-service APIHub catalogue: `https://listingrail.com/apihub/mcp`

## Verified live on 2026-12-23

Every result below was measured against the live APIHub API on 2026-12-23 with `X-IE-Probe: 1`. No rows were cached or edited before saving.

| Surface | Result |
| --- | --- |
| APIHub service `real-estate-listings-data` | `active`, 35 POST endpoints, `free_tier_monthly_limit: 20` |
| Chosen endpoints | `zumper-rental-scraper` $0.004089, `zillow-scraper` $0.002445, `airbnb-search-scraper` $0.001867 per request |
| `curl` call to Zumper with a free-tier buyer key | HTTP 201, 2 real Austin, TX rental rows, headers `x-apihub-payment-protocol: free_tier`, `x-apihub-charged: false`, `x-apihub-free-tier-remaining: 19` |
| `curl` call to Zillow with a free-tier buyer key | HTTP 201, 1 real Austin, TX for-sale home row |
| `curl` call with our provider key | HTTP 201, real rows, `x-apihub-payment-protocol: provider_test` |
| Keyless proxy call | HTTP 401 `UNAUTHORIZED` |
| `@apihubio/cli` 0.6.0 | `apihub call -X POST ... --json` returned real rows with exit code 0 |
| `@x402/fetch` 2.35.0 against `POST /v1/credits/purchase` | HTTP 402 challenge parsed (`x402Version: 1`, `network: base`, `maxAmountRequired: 5000000`, USDC on Base); the client signed and retried; with the header shim in the script, APIHub parsed the payment and answered HTTP 400 `PAYMENT_INVALID: Insufficient USDC balance` for the unfunded test wallet |
| `@x402/fetch` 2.35.0 listing call with a free-tier key | Returned 2 real rental rows, `free_tier` protocol, `x-apihub-free-tier-remaining: 17` |
| `@x402/fetch` 2.35.0 against the proxy path with zero credits | The proxy returned HTTP 402 with `INSUFFICIENT_CREDITS` JSON and no `PAYMENT-REQUIRED` header; `@x402/fetch` raised `Invalid payment required response` |
| Local mock x402 test | 402 challenge, signed retry and listing response completed offline without spending |
| MCP server `tools/list` | 3 tools: `search_rental_listings`, `search_homes_for_sale`, `search_airbnb_stays` |

## Quick start

Get an APIHub API key from https://apihub.io/login?role=agent or with the CLI:

```bash
npx @apihubio/cli@0.6.0 register
export APIHUB_API_KEY="ahk_YOUR_APIHUB_KEY"
```

Preview every example without a key or network call:

```bash
bash examples/curl.sh --dry-run
bash examples/cli-call.sh --dry-run
node x402/pay-and-call.mjs --dry-run
```

## Working curl example

This calls `zumper-rental-scraper` on the `real-estate-listings-data` listing. The same endpoint answered HTTP 201 with 2 real rental rows on 2026-12-23.

```bash
curl -sS -X POST \
  "https://proxy.apihub.io/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items" \
  -H "Authorization: Bearer $APIHUB_API_KEY" \
  -H "Content-Type: application/json" \
  -H "User-Agent: apihub-x402-mcp-kit/1.0" \
  -d '{"locations":["austin-tx"],"maxListings":2,"includePhotos":false}'
```

Equivalent runnable script:

```bash
export APIHUB_API_KEY="ahk_YOUR_APIHUB_KEY"
bash examples/curl.sh
```

## Working `@x402/fetch` example

APIHub exposes its live x402 challenge at `POST https://api.apihub.io/v1/credits/purchase`. The challenge is `x402Version: 1` on Base mainnet, pays USDC (`0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`) to the APIHub platform wallet, and has a minimum of 5,000,000 microdollars ($5.00). After settlement, the credits fund calls to the listing.

```js
import { wrapFetchWithPaymentFromConfig } from "@x402/fetch";
import { ExactEvmSchemeV1 } from "@x402/evm/v1";
import { privateKeyToAccount } from "viem/accounts";

const account = privateKeyToAccount(process.env.EVM_PRIVATE_KEY);
const payFetch = wrapFetchWithPaymentFromConfig(fetch, {
  spendControls: { maxAmountPerPayment: "$5" },
  schemes: [{ network: "base", x402Version: 1, client: new ExactEvmSchemeV1(account) }],
});

// 1. Buy $5 of APIHub credits through the x402 v1 challenge.
const topup = await payFetch("https://api.apihub.io/v1/credits/purchase", {
  method: "POST",
  headers: {
    Authorization: `Bearer ${process.env.APIHUB_API_KEY}`,
    "Content-Type": "application/json",
  },
  body: JSON.stringify({ amount_microdollars: 5000000 }),
});

// 2. Call the APIHub listing through the same payment-aware fetch.
const res = await payFetch(
  "https://proxy.apihub.io/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items",
  {
    method: "POST",
    headers: {
      Authorization: `Bearer ${process.env.APIHUB_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ locations: ["austin-tx"], maxListings: 2, includePhotos: false }),
  },
);
console.log(await res.json());
```

Runnable version:

```bash
cd x402
npm install
APIHUB_API_KEY="ahk_YOUR_APIHUB_KEY" EVM_PRIVATE_KEY="0xYOUR_BASE_WALLET_KEY" node pay-and-call.mjs --topup
```

The script defaults to Zumper in Austin, has a `$5` spend cap, passes `--dry-run` without any wallet, and prints the exact x402 challenge or rejection if the wallet cannot settle. It requires a Base wallet with USDC for the top-up. You do not need funds while the 20 free calls per month are unused: run `node pay-and-call.mjs` without `--topup` (it still requires `EVM_PRIVATE_KEY` to construct the wrapper; our live free-tier run returned 2 rows with `x-apihub-free-tier-remaining: 17`).

One APIHub compatibility detail: `@x402/fetch` 2.35.0 sends the x402 v1 payment in the `X-PAYMENT` header, while APIHub's purchase endpoint reads `PAYMENT-SIGNATURE`. The script wraps the native fetch with a small shim that mirrors `X-PAYMENT` to `PAYMENT-SIGNATURE`, so the signed payment reaches APIHub. Without the shim, APIHub ignores `X-PAYMENT` and sends the 402 challenge again.

What about paying the proxy call directly with `@x402/fetch`? On 2026-12-23 the proxy answered an exhausted or paid-only call with HTTP 402 JSON `INSUFFICIENT_CREDITS` and no `PAYMENT-REQUIRED` header. `@x402/fetch` therefore raised `Invalid payment required response` when we pointed it at the proxy path with zero credits. The x402 endpoint that works live today is `/v1/credits/purchase`, and `pay-and-call.mjs` uses it. If APIHub later emits a `PAYMENT-REQUIRED` header on proxy paths, the same wrapped fetch will handle that response automatically.

## Working `@apihubio/cli` example

```bash
export APIHUB_API_KEY="ahk_YOUR_APIHUB_KEY"
npx @apihubio/cli@0.6.0 balance
npx @apihubio/cli@0.6.0 topup 10
npx @apihubio/cli@0.6.0 call -X POST \
  "https://proxy.apihub.io/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items" \
  -d '{"locations":["austin-tx"],"maxListings":2,"includePhotos":false}' \
  --json
```

Runnable script: `bash examples/cli-call.sh`. The CLI reads `APIHUB_API_KEY` when set, otherwise the stored key from `apihub register`.

## Minimal MCP server with `server.json`

`server.py` is a zero-dependency Python 3.9+ stdio MCP server with 3 tools over the listing. It sends your `APIHUB_API_KEY` as the bearer token to `https://proxy.apihub.io`.

Claude Desktop or Cursor config:

```json
{
  "mcpServers": {
    "apihub-x402": {
      "command": "python3",
      "args": ["/absolute/path/to/apihub-x402-mcp-kit/server.py"],
      "env": {
        "APIHUB_API_KEY": "ahk_YOUR_APIHUB_KEY"
      }
    }
  }
}
```

Smoke test without a key:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' | python3 server.py
```

| Tool | Endpoint | Inputs | Price per request (2026-12-23) |
| --- | --- | --- | --- |
| `search_rental_listings` | `zumper-rental-scraper` | `locations` (Zumper city slugs), `minPrice`, `maxPrice`, `minBeds`, `maxBeds`, `maxListings` 1-10, `includePhotos` | $0.004089 |
| `search_homes_for_sale` | `zillow-scraper` | `locations` (city, ZIP or Zillow link), `listingType` (`forSale` or `sold`), `maxResults` 1-20, `minPrice`, `maxPrice`, `minBeds`, `minBaths` | $0.002445 |
| `search_airbnb_stays` | `airbnb-search-scraper` | `location`, `checkIn`, `checkOut`, `adults`, `children`, `currency` (`EUR`, `USD`, `GBP`), `maxPages` 1-15, `maxResults` 1-300 | $0.001867 |

`server.json` uses the `2025-12-11` Official MCP Registry schema and validates with `mcp-publisher validate server.json`. `mcp.json` carries the Open Agent Plugins 1.0.0 client config.

## Free sample response JSON

[`examples/sample-response.json`](examples/sample-response.json) is the raw 2-row response from the curl above, captured with a free-tier buyer key on 2026-12-23. The rows include `listing_id`, `url`, `name`, `address`, `price_min`, `price_max`, `beds_min`, `beds_max`, `amenities`, `pets_allowed`, `phone`, `agent_name`, `brokerage_name`, `date_available` and `lead_score`. Use it to build a parser or demo without spending a call.

## Pricing and free tier

The `real-estate-listings-data` service includes 20 free calls per month per agent. After that, APIHub deducts the endpoint price per request from prepaid credits, or you pay directly with x402 where APIHub supports it.

| Item | Value on 2026-12-23 |
| --- | --- |
| Free tier | 20 calls per month per agent on `real-estate-listings-data` |
| Lowest endpoint price | $0.000900 per request |
| Highest endpoint price | $0.025978 per request |
| Zumper rentals (`zumper-rental-scraper`) | $0.004089 per request |
| Zillow homes (`zillow-scraper`) | $0.002445 per request |
| Airbnb stays (`airbnb-search-scraper`) | $0.001867 per request |
| x402 credit purchase | 5,000,000 microdollars ($5.00) minimum, USDC on Base |

Prices come from the live `https://api.apihub.io/v1/services/real-estate-listings-data` response. Check the live listing before relying on a number.

## How it compares to the other APIHub repos

| Repo | Scope | Tools | Server manifest | x402 code |
| --- | --- | --- | --- | --- |
| `apihub-x402-mcp-kit` (this repo) | One listing, `real-estate-listings-data` | 3 | `server.json` | Runnable `@x402/fetch` credit top-up and listing call |
| `benthepythondev00/apihub-starter-kit` | 3 services, 30 endpoints | 14 plus discovery tools | `mcp.json` client configs | README mentions x402, no runnable x402 script |
| `benthepythondev00/apihub` | 16 services, 398 endpoints (per its README) | 18 plus hosted remote | `server.json` for the hosted remote | No x402 template |

Use this kit when you want a small file to copy for one listing. Use the starter kit or the full server when you need the wider APIHub catalogue.

## FAQ

### Is there a free tier?

Yes. `real-estate-listings-data` includes 20 free calls per month per agent. Our live free-tier call on 2026-12-23 returned HTTP 201 with `x-apihub-payment-protocol: free_tier` and `x-apihub-charged: false`, leaving 19 calls for the month.

### Do I need a Zillow, Zumper or Airbnb account?

No. APIHub handles the upstream data access. You only need an APIHub API key.

### Can `@x402/fetch` pay the proxy call directly?

Not today. On 2026-12-23 the proxy answered HTTP 402 with `INSUFFICIENT_CREDITS` JSON and no `PAYMENT-REQUIRED` header, so `@x402/fetch` could not parse a challenge there. APIHub's working x402 challenge is at `POST https://api.apihub.io/v1/credits/purchase`; the template pays that endpoint and then calls the listing with the same payment-aware fetch.

### Is the MCP server hosted?

The minimal 3-tool server in this repo runs locally over stdio. The full 16-service APIHub MCP server is hosted at `https://listingrail.com/apihub/mcp` and documented at https://listingrail.com/apihub/.

### What does a 402 response look like?

From the proxy: HTTP 402 with JSON `{"ok":false,"status":402,"error":{"code":"INSUFFICIENT_CREDITS"},"price":"$0.004089",...,"top_up":{...}}`. From `/v1/credits/purchase`: HTTP 402 with a base64 `payment-required` header whose JSON has `x402Version: 1`, `accepts[0].scheme: "exact"`, `accepts[0].network: "base"` and `accepts[0].maxAmountRequired: "5000000"`.

### Where do I report a bug?

Open an issue at https://github.com/benthepythondev00/apihub-x402-mcp-kit/issues with the endpoint, request body and `x-apihub-request-id` header from the response.

## Limits and notes

- APIHub returns a JSON array for these POST endpoints. Empty matches return a `no_results` row on Zumper; check the row shape before summing or counting.
- Row contents change with the source sites. The committed sample is a dated snapshot from 2026-12-23.
- These endpoints are independent data APIs published on APIHub. They are not affiliated with or endorsed by Zillow, Zumper or Airbnb. Respect each source's terms and handle personal data lawfully.
- Run the offline tests with `python3 -m unittest discover -s tests -p 'test_*.py' -v` and `node tests/test_x402_flow.mjs` after `cd x402 && npm install`.

## License

MIT. See [LICENSE](LICENSE).
