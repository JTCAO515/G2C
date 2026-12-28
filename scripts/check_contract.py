"""Strict baseline guard: reject unreviewed changes to existing wire definitions."""
import hashlib
import copy
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from openapi_spec_validator import validate
from cj_api.generated import ProbeResponse, ErrorResponse

ROOT = Path(__file__).resolve().parents[1]

def compatible(old, new):
    # Conservative on purpose: even optional additions require old-client evidence.
    for name, schema in old["components"]["schemas"].items():
        if new["components"]["schemas"].get(name) != schema:
            raise ValueError(f"Existing schema changed: {name}; publish a version and consumer evidence")
    for path, operations in old["paths"].items():
        for method, definition in operations.items():
            if new["paths"].get(path, {}).get(method) != definition:
                raise ValueError(f"Existing operation changed: {method} {path}")

def main():
    spec = json.loads((ROOT / "contracts/api/openapi.json").read_text())
    validate(spec)
    baseline = json.loads((ROOT / "contracts/api/baseline-1.0.0.json").read_text())
    compatible(baseline, spec)
    validators = {}
    for name in ("ProbeResponse", "ErrorResponse"):
        schema = {"$ref": f"#/components/schemas/{name}", "components": spec["components"]}
        validators[name] = Draft202012Validator(schema, format_checker=FormatChecker())
    for path in sorted((ROOT / "contracts/api/examples").glob("*.json")):
        value = json.loads(path.read_text())
        name = "ErrorResponse" if "error" in value else "ProbeResponse"
        validators[name].validate(value)
        (ErrorResponse if name == "ErrorResponse" else ProbeResponse).model_validate(value)
    invalid = json.loads((ROOT / "contracts/api/examples/normal.json").read_text())
    del invalid["request_id"]
    try:
        validators["ProbeResponse"].validate(invalid)
    except ValidationError:
        pass
    else:
        raise AssertionError("Missing request_id was accepted")
    changed = copy.deepcopy(spec)
    changed["components"]["schemas"]["ProbeResponse"]["required"].remove("request_id")
    try:
        compatible(spec, changed)
    except ValueError:
        pass
    else:
        raise AssertionError("Breaking change was accepted")
    manifest = json.loads((ROOT / "backend/migrations/manifest.json").read_text())
    versions = [item["version"] for item in manifest["migrations"]]
    assert versions == list(range(1, len(versions) + 1))
    for item in manifest["migrations"]:
        assert hashlib.sha256((ROOT / item["file"]).read_bytes()).hexdigest() == item["sha256"]
    registry = json.loads((ROOT / "backend/storage-registry.json").read_text())
    required = {"id", "owner", "status", "principal_binding", "sensitive_fields", "retention", "cleanup_hook", "restore_fence"}
    assert all(required <= set(item) for item in registry["stores"])
    # #1607: stores of public content with no account data (no cleanup inventory target) carry the same fields,
    # a retention category and the tables they hold.
    for item in registry.get("public_stores", []):
        assert required | {"retention_category", "objects"} <= set(item)
        assert item["objects"] and all(type(name) is str for name in item["objects"])
    # Build 109 WS-3: locked closed AnswerBlock.v2 schema & shared cross-stack corpus interlock.
    from datetime import datetime
    from cj_api.lio_v4.answer_block_v2 import (
        AnswerBlockV2ValidationError,
        LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256,
        load_answer_block_v2_schema,
        validate_answer_block_v2_batch,
    )
    ab_schema_path = ROOT / "contracts/ui/AnswerBlock-v2.schema.json"
    assert hashlib.sha256(ab_schema_path.read_bytes()).hexdigest() == LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256
    ab_schema = load_answer_block_v2_schema(verify_digest=True)
    Draft202012Validator.check_schema(ab_schema)
    ab_examples = json.loads((ROOT / "contracts/ui/AnswerBlock-v2.examples.json").read_text(encoding="utf-8"))
    eval_now = datetime.fromisoformat(ab_examples["evaluation_now"])
    for item in ab_examples["positive"]:
        validate_answer_block_v2_batch(item["batch"], now=eval_now)
    for item in ab_examples["negative"]:
        try:
            validate_answer_block_v2_batch(item["batch"], now=eval_now)
        except AnswerBlockV2ValidationError as exc:
            assert exc.code == item["expected_code"], f"{item['name']}: expected {item['expected_code']}, got {exc.code}"
        else:
            raise AssertionError(f"Invalid AnswerBlock.v2 example accepted: {item['name']}")
    print("PASS OpenAPI, positive/failure/unknown/conflict examples, negative schema, compatibility guard, storage registry, AnswerBlock.v2 closed schema & corpus")

if __name__ == "__main__":
    main()
