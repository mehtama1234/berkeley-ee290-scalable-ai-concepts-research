"""Build and verify integrity inventories for signed decision-review recovery materials."""
from __future__ import annotations
import hashlib, json
from pathlib import Path, PurePosixPath
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
from scripts.decision_review_registry_checkpoint import load_checkpoint, read_file, MAX_BYTES, MAX_TRUST_BYTES, canonical_digest
from scripts.decision_review_approval_registry import validate_registry
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA_PATH=ROOT/"vision/schemas/decision-review-recovery-package-manifest-v1.schema.json"
REQUIRED_ROLES={"registry_snapshot","checkpoint","checkpoint_signature","checkpoint_public_key","checkpoint_trust_manifest","retention_receipt","retention_signature","custodian_public_key","custodian_trust_manifest"}
OPTIONAL_RECEIPT_ROLES={"acceptance_receipt","acceptance_signature"}
ROLE_INPUTS={
    "registry_snapshot":"registry_snapshot","checkpoint":"checkpoint","checkpoint_signature":"checkpoint_signature",
    "checkpoint_public_key":"checkpoint_public_key","checkpoint_trust_manifest":"checkpoint_trust_manifest",
    "retention_receipt":"retention_receipt","retention_signature":"retention_signature",
    "custodian_public_key":"custodian_public_key","custodian_trust_manifest":"custodian_trust_manifest",
    "acceptance_receipt":"acceptance_receipt","acceptance_signature":"acceptance_signature",
}

def read_schema():
    schema=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema); return schema

def relative_file(path:Path,root:Path)->tuple[str,str,int]:
    root=root.resolve(strict=True)
    absolute=Path(path).absolute()
    try: rel=absolute.relative_to(root)
    except ValueError: raise ValueError("recovery_artifact_outside_package_root") from None
    rel_text=rel.as_posix()
    _validate_relative(rel_text)
    sha,size,raw=hash_file_no_follow(root/rel,max_bytes=MAX_BYTES,collect_bytes=True)
    if raw is None: raise ValueError("recovery_artifact_read_failed")
    return rel_text,sha,size

def _validate_relative(value:str)->None:
    path=PurePosixPath(value)
    if (not value or path.is_absolute() or ".." in path.parts or "." in path.parts
            or "\\" in value or value.startswith("/")):
        raise ValueError("recovery_package_path_invalid")

def build_manifest(package_root:Path,files:dict[str,Path],checkpoint_pin:str,custodian_pin:str)->dict:
    if not REQUIRED_ROLES.issubset(files) or (bool(OPTIONAL_RECEIPT_ROLES & files.keys()) and not OPTIONAL_RECEIPT_ROLES.issubset(files)):
        raise ValueError("recovery_package_missing_required_roles_or_acceptance_pair")
    root=package_root.resolve(strict=True)
    entries=[]; paths=set()
    for role,path in sorted(files.items()):
        rel,sha,size=relative_file(path,root)
        if rel in paths: raise ValueError("recovery_package_paths_must_be_unique")
        paths.add(rel); entries.append({"role":role,"path":rel,"sha256":sha,"size_bytes":size})
    by_role={entry["role"]:root/entry["path"] for entry in entries}
    checkpoint=load_checkpoint(by_role["checkpoint"])
    if checkpoint["signer_trust_manifest_sha256"]!=checkpoint_pin:
        raise ValueError("checkpoint_policy_pin_mismatch")
    if hashlib.sha256(read_file(by_role["checkpoint_trust_manifest"],MAX_TRUST_BYTES)).hexdigest()!=checkpoint_pin:
        raise ValueError("checkpoint_policy_file_hash_mismatch")
    if hashlib.sha256(read_file(by_role["custodian_trust_manifest"],MAX_TRUST_BYTES)).hexdigest()!=custodian_pin:
        raise ValueError("custodian_policy_file_hash_mismatch")
    snapshot=read_file(by_role["registry_snapshot"],MAX_BYTES)
    records=validate_registry(snapshot)
    if hashlib.sha256(snapshot).hexdigest()!=checkpoint["registry_sha256"] or len(records)!=checkpoint["entry_count"]:
        raise ValueError("recovery_snapshot_does_not_match_checkpoint")
    result={"schema":"aetherstack.decision-review-recovery-package-manifest/1",
            "checkpoint_sha256":checkpoint["checkpoint_sha256"],"registry_sha256":checkpoint["registry_sha256"],
            "checkpoint_trust_manifest_sha256":checkpoint_pin,"custodian_trust_manifest_sha256":custodian_pin,
            "files":entries}
    result["package_manifest_sha256"]=canonical_digest(result)
    Draft202012Validator(read_schema()).validate(result)
    return result

def verify_manifest(manifest_path:Path,expected_checkpoint_pin:str,expected_custodian_pin:str)->tuple[dict,dict[str,Path]]:
    _,_,raw=hash_file_no_follow(manifest_path,max_bytes=MAX_BYTES,collect_bytes=True)
    if raw is None: raise ValueError("recovery_manifest_read_failed")
    manifest=decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(read_schema()).validate(manifest)
    observed=canonical_digest({key:value for key,value in manifest.items() if key!="package_manifest_sha256"})
    if observed!=manifest["package_manifest_sha256"]: raise ValueError("recovery_manifest_sha256_mismatch")
    if (manifest["checkpoint_trust_manifest_sha256"]!=expected_checkpoint_pin
            or manifest["custodian_trust_manifest_sha256"]!=expected_custodian_pin):
        raise ValueError("externally_supplied_policy_pin_mismatch")
    root=manifest_path.parent.resolve(strict=True)
    roles={}; seen_paths=set()
    for item in manifest["files"]:
        role=item["role"]
        if role in roles: raise ValueError("recovery_manifest_duplicate_role")
        _validate_relative(item["path"])
        if item["path"] in seen_paths: raise ValueError("recovery_manifest_duplicate_path")
        seen_paths.add(item["path"])
        path=root.joinpath(*PurePosixPath(item["path"]).parts)
        sha,size,_=hash_file_no_follow(path,max_bytes=MAX_BYTES,collect_bytes=True)
        if sha!=item["sha256"] or size!=item["size_bytes"]: raise ValueError(f"recovery_artifact_digest_mismatch:{role}")
        roles[role]=path
    if not REQUIRED_ROLES.issubset(roles) or (bool(OPTIONAL_RECEIPT_ROLES & roles.keys()) and not OPTIONAL_RECEIPT_ROLES.issubset(roles)):
        raise ValueError("recovery_manifest_missing_required_roles_or_acceptance_pair")
    checkpoint=load_checkpoint(roles["checkpoint"])
    if (checkpoint["checkpoint_sha256"]!=manifest["checkpoint_sha256"]
            or checkpoint["registry_sha256"]!=manifest["registry_sha256"]
            or checkpoint["signer_trust_manifest_sha256"]!=expected_checkpoint_pin):
        raise ValueError("recovery_manifest_checkpoint_binding_mismatch")
    return manifest,roles
