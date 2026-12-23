#!/usr/bin/env python3
"""APIHub x402 MCP Kit: minimal stdio MCP server over the APIHub real estate listing.

Exposes 3 tools over APIHub's Real Estate Listings API (service slug
`real-estate-listings-data`, 20 free calls per month per agent):
  search_rental_listings  -> zumper-rental-scraper
  search_homes_for_sale   -> zillow-scraper
  search_airbnb_stays     -> airbnb-search-scraper

Set APIHUB_API_KEY to your APIHub key (ahk_...). Each tools/call POSTs the JSON
body to https://proxy.apihub.io and returns APIHub's JSON rows unchanged. No key,
wallet key or response data is logged or stored.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

VERSION = "1.0.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PROXY_BASE = os.environ.get("APIHUB_PROXY_BASE", "https://proxy.apihub.io").rstrip("/")
SERVICE = "real-estate-listings-data"
TIMEOUT = 180
MAX_CHARS = 400_000
BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36 apihub-x402-mcp-kit/1.0"
)
REPO = "https://github.com/benthepythondev00/apihub-x402-mcp-kit"
LISTING = "https://apihub.io/marketplace/real-estate-listings-data"
DOCS = "https://listingrail.com/apihub/"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_rental_listings",
        "title": "Search Zumper rental listings",
        "description": (
            "Search US rental listings on Zumper (service real-estate-listings-data, endpoint "
            "zumper-rental-scraper, $0.004089 per request, 20 free calls/month). Returns up to 10 "
            "rows per city with address, rent range, beds, baths, amenities, pets and lead_score. "
            "Requires APIHUB_API_KEY on the server."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "locations": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 50,
                    "description": "Zumper US city slugs such as austin-tx or san-francisco-ca.",
                    "default": ["austin-tx"],
                },
                "minPrice": {"type": "integer", "minimum": 0, "maximum": 100000, "description": "Minimum monthly rent in USD."},
                "maxPrice": {"type": "integer", "minimum": 0, "maximum": 100000, "description": "Maximum monthly rent in USD."},
                "minBeds": {"type": "integer", "minimum": 0, "maximum": 5, "description": "Minimum bedrooms; 0 includes studios."},
                "maxBeds": {"type": "integer", "minimum": 0, "maximum": 5, "description": "Maximum bedrooms."},
                "maxListings": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 2,
                    "description": "Maximum listings per city (1 to 10).",
                },
                "includePhotos": {
                    "type": "boolean",
                    "default": False,
                    "description": "Add image_ids and image_count to each listing row.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_homes_for_sale",
        "title": "Search Zillow homes for sale",
        "description": (
            "Search Zillow homes for sale or recently sold homes by city, ZIP code or Zillow link "
            "(service real-estate-listings-data, endpoint zillow-scraper, $0.002445 per request, "
            "20 free calls/month). Returns up to 20 rows with price, address, beds, baths, "
            "living area and listing URL. Requires APIHUB_API_KEY on the server."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "locations": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 20,
                    "description": "City and state, ZIP code or Zillow search link.",
                    "default": ["Austin, TX"],
                },
                "listingType": {
                    "enum": ["forSale", "sold"],
                    "type": "string",
                    "default": "forSale",
                    "description": "For-sale listings or recently sold homes.",
                },
                "maxResults": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 5,
                    "description": "Maximum rows per call (1 to 20).",
                },
                "minPrice": {"type": "integer", "minimum": 0, "maximum": 100000000, "description": "Minimum price in USD."},
                "maxPrice": {"type": "integer", "minimum": 0, "maximum": 100000000, "description": "Maximum price in USD."},
                "minBeds": {"type": "integer", "minimum": 0, "maximum": 10, "description": "Minimum bedrooms."},
                "minBaths": {"type": "integer", "minimum": 0, "maximum": 10, "description": "Minimum bathrooms."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_airbnb_stays",
        "title": "Search Airbnb stays",
        "description": (
            "Search Airbnb stays with the exact stay total and price breakdown for check-in and "
            "check-out dates (service real-estate-listings-data, endpoint airbnb-search-scraper, "
            "$0.001867 per request, 20 free calls/month). Requires APIHUB_API_KEY on the server."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "location": {
                    "type": "string",
                    "default": "Berlin, Germany",
                    "description": "Destination passed to Airbnb search.",
                },
                "checkIn": {"type": "string", "description": "YYYY-MM-DD arrival date; supply with checkOut."},
                "checkOut": {"type": "string", "description": "YYYY-MM-DD departure date; supply with checkIn."},
                "adults": {"type": "integer", "minimum": 1, "maximum": 16, "default": 2, "description": "Number of adults."},
                "children": {"type": "integer", "minimum": 0, "maximum": 10, "default": 0, "description": "Number of children."},
                "infants": {"type": "integer", "minimum": 0, "maximum": 5, "default": 0, "description": "Number of infants."},
                "pets": {"type": "integer", "minimum": 0, "maximum": 5, "default": 0, "description": "Number of pets."},
                "currency": {
                    "enum": ["EUR", "USD", "GBP"],
                    "type": "string",
                    "default": "EUR",
                    "description": "Display currency requested from Airbnb.",
                },
                "maxPages": {"type": "integer", "minimum": 1, "maximum": 15, "default": 1, "description": "Result pages to scan (1 to 15)."},
                "maxResults": {"type": "integer", "minimum": 1, "maximum": 300, "default": 3, "description": "Maximum rows (1 to 300)."},
            },
            "additionalProperties": False,
        },
    },
]

ENDPOINTS = {
    "search_rental_listings": "zumper-rental-scraper",
    "search_homes_for_sale": "zillow-scraper",
    "search_airbnb_stays": "airbnb-search-scraper",
}
TOOL_BY_NAME = {tool["name"]: tool for tool in TOOLS}


def tool_result(data: Any, is_error: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "content": [{"type": "text", "text": json.dumps(data, default=str, ensure_ascii=False)}],
        "isError": is_error,
    }
    if not is_error and isinstance(data, dict):
        out["structuredContent"] = data
    return out


def _validate_value(value: Any, spec: Dict[str, Any], label: str) -> Optional[str]:
    if "enum" in spec and value not in spec["enum"]:
        return f"{label} must be one of: {', '.join(str(v) for v in spec['enum'])}"
    expected = spec.get("type")
    if expected == "string" and not isinstance(value, str):
        return f"{label} must be a string"
    if expected == "boolean" and not isinstance(value, bool):
        return f"{label} must be a boolean"
    if expected == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        return f"{label} must be an integer"
    if expected == "array":
        if not isinstance(value, list):
            return f"{label} must be an array"
        item_type = (spec.get("items") or {}).get("type")
        if item_type == "string" and not all(isinstance(item, str) for item in value):
            return f"{label} must be an array of strings"
        if "maxItems" in spec and len(value) > spec["maxItems"]:
            return f"{label} allows at most {spec['maxItems']} items"
    if expected == "integer":
        if "minimum" in spec and value < spec["minimum"]:
            return f"{label} must be >= {spec['minimum']}"
        if "maximum" in spec and value > spec["maximum"]:
            return f"{label} must be <= {spec['maximum']}"
    return None


def build_body(tool: Dict[str, Any], arguments: Any) -> Dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ValueError("arguments must be a JSON object")
    schema = tool["schema"]
    properties = schema["properties"]
    unknown = sorted(set(arguments) - set(properties))
    if unknown:
        raise ValueError(f"Unknown parameter(s): {', '.join(unknown)}. Allowed: {', '.join(properties)}.")
    body: Dict[str, Any] = {}
    for key, spec in properties.items():
        if key in arguments and arguments[key] is not None:
            value = arguments[key]
        elif "default" in spec:
            value = spec["default"]
        else:
            continue
        error = _validate_value(value, spec, key)
        if error:
            raise ValueError(f"{error} for {tool['name']}.")
        body[key] = value
    return body


def fetch_listing(actor: str, body: Dict[str, Any], api_key: str) -> tuple[int, str]:
    url = f"{PROXY_BASE}/{SERVICE}/benthepythondev~{actor}/run-sync-get-dataset-items"
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": BROWSER_UA,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def call_tool(name: str, arguments: Any) -> Dict[str, Any]:
    tool = TOOL_BY_NAME.get(name)
    if tool is None:
        raise ValueError(f"Unknown tool '{name}'. Available: {', '.join(TOOL_BY_NAME)}.")
    body = build_body(tool, arguments)
    api_key = os.environ.get("APIHUB_API_KEY", "").strip()
    if not api_key:
        return tool_result(
            {
                "error": "An APIHub API key is required. Set APIHUB_API_KEY in the server environment.",
                "getKey": "https://apihub.io/login?role=agent",
                "cli": "npx @apihubio/cli@0.6.0 register",
                "listing": LISTING,
            },
            is_error=True,
        )
    actor = ENDPOINTS[name]
    try:
        status, text = fetch_listing(actor, body, api_key)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return tool_result(
            {"error": "APIHub request failed.", "detail": type(exc).__name__, "endpoint": actor, "listing": LISTING},
            is_error=True,
        )
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS]
    try:
        data: Any = json.loads(text)
    except ValueError:
        data = None
    if 200 <= status < 300 and data is not None:
        return tool_result(data)
    return tool_result(
        {
            "upstreamStatus": status,
            "response": data if data is not None else text[:2000],
            "endpoint": actor,
            "listing": LISTING,
            "hint": (
                "HTTP 402 INSUFFICIENT_CREDITS means the 20 monthly free calls are used and the credit balance is low. "
                "Top up with `npx @apihubio/cli topup 10` or run x402/pay-and-call.mjs --topup."
                if status == 402
                else "Check the tool input schema with tools/list."
            ),
        },
        is_error=True,
    )


def answer(msg_id: Any, result: Optional[Dict[str, Any]] = None, error: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, **({"error": error} if error else {"result": result})}


def handle(msg: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        msg_id = msg.get("id") if isinstance(msg, dict) else None
        return answer(msg_id, error={"code": -32600, "message": "Invalid request"})
    if "id" not in msg:
        return None
    method, params, msg_id = msg["method"], msg.get("params") or {}, msg["id"]
    if method == "initialize":
        asked = params.get("protocolVersion") if isinstance(params, dict) else None
        return answer(
            msg_id,
            {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "apihub-x402-mcp-kit", "title": "APIHub real estate listings", "version": VERSION},
                "instructions": (
                    "3 tools over APIHub's Real Estate Listings API (real-estate-listings-data): "
                    "search_rental_listings (Zumper), search_homes_for_sale (Zillow) and search_airbnb_stays. "
                    "Set APIHUB_API_KEY to your APIHub key from https://apihub.io/. The service includes 20 free "
                    "calls per month per agent, then charges each endpoint's per-request price."
                ),
            },
        )
    if method == "ping":
        return answer(msg_id, {})
    if method == "tools/list":
        return answer(
            msg_id,
            {
                "tools": [
                    {
                        "name": tool["name"],
                        "title": tool["title"],
                        "description": tool["description"],
                        "inputSchema": tool["schema"],
                        "annotations": {"readOnlyHint": True, "openWorldHint": True},
                    }
                    for tool in TOOLS
                ]
            },
        )
    if method in ("resources/list", "prompts/list"):
        return answer(msg_id, {method.split("/")[0]: []})
    if method == "tools/call":
        if not isinstance(params, dict):
            params = {}
        try:
            return answer(msg_id, call_tool(params.get("name", ""), params.get("arguments") or {}))
        except ValueError as exc:
            return answer(msg_id, error={"code": -32602, "message": str(exc)})
    return answer(msg_id, error={"code": -32601, "message": f"Method not found: {method}"})


def main() -> int:
    if "--version" in sys.argv[1:] or "-V" in sys.argv[1:]:
        print(f"apihub-x402-mcp-kit {VERSION}")
        return 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}) + "\n"
            )
            sys.stdout.flush()
            continue
        response = handle(msg)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False, default=str) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
