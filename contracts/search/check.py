# /// script
# requires-python = ">=3.13"
# dependencies = ["jsonschema==4.26.0", "PyYAML==6.0.3"]
# ///

"""Validate the search schemas and their shared examples."""

from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent
GROUPS = ("songs", "albums", "artists")
# Unicode White_Space, also used by the RPC and client length rules.
QUERY_WHITESPACE = (
    "\t\n\v\f\r \u0085\u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)


def read_yaml(relative_path: str) -> Any:
    return yaml.safe_load((ROOT / relative_path).read_text(encoding="utf-8"))


def load_validator(relative_path: str) -> Draft202012Validator:
    schema = read_yaml(relative_path)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    request_validator = load_validator("request.schema.yaml")
    response_validator = load_validator("response.schema.yaml")

    catalog = read_yaml("examples/catalog.yaml")
    response_validator.validate(catalog)
    catalog_by_group = {
        group: {hit["mbid"]: hit for hit in catalog[group]} for group in GROUPS
    }
    for group in GROUPS:
        require(len(catalog_by_group[group]) == len(catalog[group]), f"Duplicate {group} catalog MBID.")

    cases = read_yaml("examples/cases.yaml")
    require(bool(cases), "Expected at least one search case.")
    require(len({case["name"] for case in cases}) == len(cases), "Search case names must be unique.")
    for case in cases:
        name = case["name"]
        request = case["request"]
        request_validator.validate(request)
        length = len(request["query_text"].strip(QUERY_WHITESPACE))

        if "sqlstate" in case:
            require(
                case["sqlstate"] == "22023" and length > 128 and "response" not in case,
                f"{name}: expected a length validation error without a success payload.",
            )
            continue

        response = case["response"]
        response_validator.validate(response)
        require(length <= 128, f"{name}: overlong query has a success payload.")
        limit = min(20, max(1, request.get("per_type_limit", 5)))
        for group in GROUPS:
            hits = response[group]
            require(length >= 2 or not hits, f"{name}: short query returned {group}.")
            require(len(hits) <= limit, f"{name}: {group} exceeded the effective limit.")
            require(len({hit["mbid"] for hit in hits}) == len(hits), f"{name}: duplicate {group} MBID.")
            for hit in hits:
                require(
                    catalog_by_group[group].get(hit["mbid"]) == hit,
                    f"{name}: {group} hit does not match the example catalog.",
                )

    invalid_requests = read_yaml("examples/invalid-requests.yaml")
    for case in invalid_requests:
        require(
            not request_validator.is_valid(case["request"]),
            f"{case['name']}: invalid arguments passed the request schema.",
        )
    v2_request = load_validator("v2/request.schema.yaml")
    v2_response = load_validator("v2/response.schema.yaml")
    fixture = read_yaml("v2/examples.yaml")
    for case in fixture["cases"]:
        v2_request.validate(case["request"])
        v2_response.validate(case["response"])
        hits = case["response"]["results"]
        limit = min(20, max(1, case["request"].get("result_limit", 15)))
        identities = {(hit["type"], hit["mbid"]) for hit in hits}
        require(len(identities) == len(hits) <= limit, f"{case['name']}: invalid ranked results.")
    for case in invalid_requests:
        request = dict(case["request"])
        if "per_type_limit" in request:
            request["result_limit"] = request.pop("per_type_limit")
        require(not v2_request.is_valid(request), f"{case['name']}: v2 accepted invalid input.")
    print(f"Validated v2 schemas and {len(fixture['cases'])} global ranking cases.")
    print(f"Validated search schemas, {len(cases)} RPC cases, and {len(invalid_requests)} invalid requests.")


if __name__ == "__main__":
    main()
