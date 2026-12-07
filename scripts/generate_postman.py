"""Build docs/api/PakRent_Verify.postman_collection.json from the OpenAPI schema (no hand-maintained duplication).
Run: python manage.py spectacular --format openapi-json --file docs/api/openapi.json && python scripts/generate_postman.py"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
schema = json.loads((ROOT / "docs/api/openapi.json").read_text())


def example(s, comps, depth=0):
    if depth > 4 or not isinstance(s, dict):
        return None
    if "$ref" in s:
        return example(comps[s["$ref"].split("/")[-1]], comps, depth + 1)
    if "allOf" in s:
        return example(s["allOf"][0], comps, depth + 1)
    if "enum" in s:
        return s["enum"][0]
    t = s.get("type")
    if t == "object" or "properties" in s:
        return {k: example(v, comps, depth + 1) for k, v in s.get("properties", {}).items()
                if not v.get("readOnly")}
    if t == "array":
        return [example(s.get("items", {}), comps, depth + 1)]
    fmt = s.get("format", "")
    return {"integer": 0, "number": 0, "boolean": False}.get(t) if t != "string" else (
        "2027-01-01" if fmt == "date" else "user@example.invalid" if fmt == "email" else
        "00000000-0000-0000-0000-000000000000" if fmt == "uuid" else "string")


comps = schema.get("components", {}).get("schemas", {})
folders = {}
for path, ops in schema["paths"].items():
    for method, op in ops.items():
        if method not in ("get", "post", "patch", "put", "delete"):
            continue
        tag = (op.get("tags") or ["other"])[0]
        url_path = re.sub(r"\{(\w+)\}", r":\1", path)
        item = {"name": f"{method.upper()} {path}", "request": {
            "method": method.upper(),
            "header": [{"key": "Content-Type", "value": "application/json"},
                       {"key": "Idempotency-Key", "value": "{{$guid}}", "disabled": method == "get"}],
            "url": {"raw": "{{base_url}}" + url_path, "host": ["{{base_url}}"],
                    "path": [p for p in url_path.split("/") if p]},
            "description": op.get("description", "")}}
        body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
        if body:
            item["request"]["body"] = {"mode": "raw", "raw": json.dumps(example(body, comps), indent=2)}
        if not op.get("security") == [{}] and tag not in ("auth",):
            item["request"]["auth"] = {"type": "bearer", "bearer": [{"key": "token", "value": "{{access_token}}"}]}
        folders.setdefault(tag, []).append(item)

collection = {
    "info": {"name": "PakRent Verify API v1", "schema":
             "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
             "description": "Generated from the OpenAPI schema. Set base_url (e.g. http://127.0.0.1:8000) and "
                            "access_token (from POST /api/v1/auth/login/). Government integrations are simulated."},
    "variable": [{"key": "base_url", "value": "http://127.0.0.1:8000"}, {"key": "access_token", "value": ""}],
    "item": [{"name": tag, "item": items} for tag, items in sorted(folders.items())],
}
out = ROOT / "docs/api/PakRent_Verify.postman_collection.json"
out.write_text(json.dumps(collection, indent=2))
print(f"wrote {out} with {sum(len(i) for i in folders.values())} requests")
