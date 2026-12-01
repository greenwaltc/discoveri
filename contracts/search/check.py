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


def check_ranked(
    fixture: dict, request_validator: Draft202012Validator,
    response_validator: Draft202012Validator, response_fields: tuple[str, ...],
) -> int:
    catalog = {}
    for hit in fixture["catalog"]:
        response_validator.validate({"results": [hit]})
        identity = (hit["type"], hit["mbid"])
        require(identity not in catalog, f"Duplicate catalog identity: {identity}.")
        catalog[identity] = hit

    cases = fixture["cases"]
    require(bool(cases), "Expected at least one search case.")
    require(
        len({case["name"] for case in cases}) == len(cases),
        "Search case names must be unique.",
    )
    for case in cases:
        name = case["name"]
        request = case["request"]
        request_validator.validate(request)
        length = len(request["query_text"].strip(QUERY_WHITESPACE))
        require(length <= 128, f"{name}: overlong query has a success payload.")
        limit = min(20, max(1, request.get("result_limit", 15)))
        for field in response_fields:
            response = case[field]
            response_validator.validate(response)
            hits = response["results"]
            require(length >= 2 or not hits, f"{name}: short query returned hits.")
            identities = {(hit["type"], hit["mbid"]) for hit in hits}
            require(
                len(identities) == len(hits) <= limit, f"{name}: invalid ranked results."
            )
            for hit in hits:
                require(
                    catalog.get((hit["type"], hit["mbid"])) == hit,
                    f"{name}: hit does not match the example catalog.",
                )
    return len(cases)


def main() -> None:
    request_validator = load_validator("request.schema.yaml")
    response_validator = load_validator("response.schema.yaml")
    ranked_count = check_ranked(
        read_yaml("examples/ranked.yaml"), request_validator, response_validator, ("response",)
    )
    intent_count = check_ranked(
        read_yaml("examples/artist-title.yaml"), request_validator, response_validator, ("v1", "v2")
    )
    quality_count = check_ranked(
        read_yaml("examples/text-quality.yaml"), request_validator, response_validator,
        ("v1", "guide_1_v2", "v2"),
    )
    release_count = check_ranked(
        read_yaml("examples/release-context.yaml"), request_validator, response_validator,
        ("guide_2_v2", "v2"),
    )

    invalid_requests = read_yaml("examples/invalid-requests.yaml")
    for case in invalid_requests:
        require(
            not request_validator.is_valid(case["request"]),
            f"{case['name']}: invalid arguments passed the request schema.",
        )
    print(
        f"Validated search schemas, {ranked_count} v1 cases, "
        f"{intent_count} artist/title cases, {quality_count} text-quality cases, "
        f"{release_count} release-context cases, "
        f"and {len(invalid_requests)} invalid requests."
    )


if __name__ == "__main__":
    main()
