#!/usr/bin/env python3
"""Create and verify signed Lab 09 cohort-split custody attestations."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import read_file, canonical_digest, MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

KIND = "lab09_split_custody_attestation"
SCHEMA = ROOT / "vision/schemas/lab09-split-custody-attestation-v1.schema.json"


def _schema() -> dict:
    return decode_unique_json(SCHEMA.read_text(encoding="utf-8"))


def _load_manifest(path: Path) -> tuple[dict, bytes]:
    raw = read_file(path, MAX_BYTES)
    manifest = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != "aetherstack.lab09-calibration-cohort/1":
        raise ValueError("lab09_cohort_manifest_invalid")
    calibration = manifest.get("calibration_task_ids")
    confirmatory = manifest.get("confirmatory_task_ids")
    if (not isinstance(calibration, list) or not calibration or not all(isinstance(x, str) and x for x in calibration)
            or not isinstance(confirmatory, list) or not confirmatory or not all(isinstance(x, str) and x for x in confirmatory)
            or len(set(calibration)) != len(calibration) or len(set(confirmatory)) != len(confirmatory)
            or set(calibration) & set(confirmatory)):
        raise ValueError("lab09_cohort_split_not_disjoint")
    return manifest, raw


def _commitment(ids: list[str]) -> str:
    return canonical_digest(sorted(ids))


def create_attestation(manifest_path: Path, *, attestation_id: str, custodian_id: str,
        custody_controls_reference: str, access_policy_reference: str, trust_manifest_sha256: str,
        valid_for_seconds: int = 86400, now: datetime | None = None) -> dict:
    if type(valid_for_seconds) is not int or not 1 <= valid_for_seconds <= 365 * 86400:
        raise ValueError("lab09_custody_validity_invalid")
    if not all(isinstance(x, str) and x.strip() for x in (attestation_id, custodian_id, custody_controls_reference, access_policy_reference)):
        raise ValueError("lab09_custody_identity_or_reference_invalid")
    manifest, raw = _load_manifest(manifest_path)
    issued = now or datetime.now(timezone.utc)
    if issued.tzinfo is None or issued.utcoffset() is None:
        raise ValueError("lab09_custody_time_requires_timezone")
    value = {"schema":"aetherstack.lab09-split-custody-attestation/1", "attestation_id":attestation_id,
        "custodian_id":custodian_id, "cohort_manifest_sha256":hashlib.sha256(raw).hexdigest(),
        "calibration_cohort_id":manifest["calibration_cohort_id"],
        "confirmatory_cohort_id":manifest["confirmatory_cohort_id"],
        "calibration_task_ids_sha256":_commitment(manifest["calibration_task_ids"]),
        "confirmatory_task_ids_sha256":_commitment(manifest["confirmatory_task_ids"]),
        "custody_controls_reference":custody_controls_reference.strip(),
        "access_policy_reference":access_policy_reference.strip(),
        "attested_at":issued.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
        "valid_until":(issued.astimezone(timezone.utc)+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00","Z"),
        "trust_manifest_sha256":trust_manifest_sha256}
    value["attestation_sha256"] = canonical_digest(value)
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(value)
    return value


def sign_attestation(attestation_path: Path, private_key_path: Path) -> dict:
    value = decode_unique_json(read_file(attestation_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(value)
    if canonical_digest({k:v for k,v in value.items() if k != "attestation_sha256"}) != value["attestation_sha256"]:
        raise ValueError("lab09_custody_attestation_digest_mismatch")
    private = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("lab09_custody_requires_ed25519_key")
    public_der = private.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['attestation_sha256']}".encode()
    return {"schema":"aetherstack.external-governance-receipt-signature/1", "algorithm":"Ed25519",
        "artifact_kind":KIND, "artifact_sha256":value["attestation_sha256"], "key_id":key_id,
        "signature_base64":base64.b64encode(private.sign(message)).decode()}


def verify_attestation(attestation_path: Path, signature_path: Path, public_key_path: Path,
        trust_manifest_path: Path, trust_manifest_sha256: str, cohort_manifest_path: Path,
        *, now: datetime | None = None) -> dict:
    value = decode_unique_json(read_file(attestation_path, MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_schema(), format_checker=FormatChecker()).validate(value)
    if canonical_digest({k:v for k,v in value.items() if k != "attestation_sha256"}) != value["attestation_sha256"]:
        raise ValueError("lab09_custody_attestation_digest_mismatch")
    manifest, raw = _load_manifest(cohort_manifest_path)
    if (value["cohort_manifest_sha256"] != hashlib.sha256(raw).hexdigest()
            or value["calibration_cohort_id"] != manifest["calibration_cohort_id"]
            or value["confirmatory_cohort_id"] != manifest["confirmatory_cohort_id"]
            or value["calibration_task_ids_sha256"] != _commitment(manifest["calibration_task_ids"])
            or value["confirmatory_task_ids_sha256"] != _commitment(manifest["confirmatory_task_ids"])):
        raise ValueError("lab09_custody_manifest_or_split_commitment_mismatch")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("lab09_custody_requires_ed25519_public_key")
    public_der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    signature = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    signature_schema = decode_unique_json((ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json").read_text())
    Draft202012Validator(signature_schema, format_checker=FormatChecker()).validate(signature)
    if (signature["artifact_kind"] != KIND or signature["artifact_sha256"] != value["attestation_sha256"]
            or signature["key_id"] != key_id):
        raise ValueError("lab09_custody_signature_binding_invalid")
    message = f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['attestation_sha256']}".encode()
    try:
        public.verify(base64.b64decode(signature["signature_base64"], validate=True), message)
    except (InvalidSignature, ValueError):
        raise ValueError("lab09_custody_signature_invalid") from None
    trust_bytes = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    trust = verify_trust_manifest(trust_bytes, expected_sha256=trust_manifest_sha256, key_id=key_id,
        artifact_kind=KIND, now=now)
    if value["trust_manifest_sha256"] != trust_manifest_sha256 or trust["owner"] != value["custodian_id"]:
        raise ValueError("lab09_custody_trust_owner_or_pin_mismatch")
    instant = now or datetime.now(timezone.utc)
    issued = datetime.fromisoformat(value["attested_at"].replace("Z","+00:00"))
    expires = datetime.fromisoformat(value["valid_until"].replace("Z","+00:00"))
    if issued > instant or expires <= instant or expires <= issued:
        raise ValueError("lab09_custody_attestation_expired_or_invalid")
    return {"valid_attestation":True, "attestation_sha256":value["attestation_sha256"],
        "custodian_id":value["custodian_id"], "cohort_manifest_sha256":value["cohort_manifest_sha256"],
        "calibration_task_ids_sha256":value["calibration_task_ids_sha256"],
        "confirmatory_task_ids_sha256":value["confirmatory_task_ids_sha256"],
        "signed_under_pinned_trust_manifest":True, "custody_controls_truth_independently_verified":False,
        "split_custody_verified":False, "held_out_execution_authorized":False,
        "production_access_granted":False}


def _write(path: Path, value: dict) -> None:
    atomic_create_artifact(path, (json.dumps(value, sort_keys=True, indent=2)+"\n").encode(), mode=0o600)


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest="command",required=True)
    create=sub.add_parser("create"); create.add_argument("manifest",type=Path); create.add_argument("--attestation-id",required=True); create.add_argument("--custodian-id",required=True); create.add_argument("--custody-controls-reference",required=True); create.add_argument("--access-policy-reference",required=True); create.add_argument("--trust-manifest-sha256",required=True); create.add_argument("--valid-for-seconds",type=int,default=86400); create.add_argument("--output",type=Path,required=True)
    sign=sub.add_parser("sign"); sign.add_argument("attestation",type=Path); sign.add_argument("--private-key",type=Path,required=True); sign.add_argument("--output",type=Path,required=True)
    verify=sub.add_parser("verify"); verify.add_argument("attestation",type=Path); verify.add_argument("--signature",type=Path,required=True); verify.add_argument("--public-key",type=Path,required=True); verify.add_argument("--trust-manifest",type=Path,required=True); verify.add_argument("--trust-manifest-sha256",required=True); verify.add_argument("--cohort-manifest",type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.command=="create":
            value=create_attestation(args.manifest,attestation_id=args.attestation_id,custodian_id=args.custodian_id,custody_controls_reference=args.custody_controls_reference,access_policy_reference=args.access_policy_reference,trust_manifest_sha256=args.trust_manifest_sha256,valid_for_seconds=args.valid_for_seconds); _write(args.output,value); result={"created":True,"attestation_sha256":value["attestation_sha256"],"split_custody_verified":False}
        elif args.command=="sign":
            value=sign_attestation(args.attestation,args.private_key); _write(args.output,value); result={"signed":True,"key_id":value["key_id"],"production_access_granted":False}
        else: result=verify_attestation(args.attestation,args.signature,args.public_key,args.trust_manifest,args.trust_manifest_sha256,args.cohort_manifest)
        print(json.dumps(result,sort_keys=True)); return 0
    except Exception as exc:
        print(json.dumps({"valid_attestation":False,"error":str(exc),"split_custody_verified":False,"held_out_execution_authorized":False,"production_access_granted":False},sort_keys=True)); return 2

if __name__=="__main__":
    raise SystemExit(main())
