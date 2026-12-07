#!/usr/bin/env python3
"""Create and verify a two-custodian signed roster recovery drill record."""
from __future__ import annotations
import argparse, base64, hashlib, json, re, sys
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_KEY_BYTES
from services.common.strict_json import decode_unique_json

SCHEMA=ROOT/"vision/schemas/provider-audit-roster-recovery-drill-v1.schema.json"
DOMAIN=b"aetherstack-provider-audit-roster-recovery-drill-v1\0"
MAX_DRILL_BYTES=1024*1024

def _canonical(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def _key_id(key):
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()
def _schema():
    schema=decode_unique_json(SCHEMA.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema); return schema
def _validate(record): Draft202012Validator(_schema(),format_checker=FormatChecker()).validate(record)

def create_drill(claims:dict)->dict:
    if not isinstance(claims,dict): raise ValueError("recovery_drill_claims_must_be_object")
    record={"schema":"aetherstack.provider-audit-roster-recovery-drill/1",**claims}
    record.setdefault("performed_at",datetime.now(timezone.utc).isoformat().replace("+00:00","Z"))
    record["production_access_granted"]=False
    errors=[]
    for name in ("custody_package_sha256","restored_package_sha256","expected_roster_sha256","restored_roster_sha256"):
        value=record.get(name)
        if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value): errors.append(name+"_invalid")
    if record.get("primary_custodian_id")==record.get("witness_custodian_id"): errors.append("custodians_must_be_distinct")
    evidence=record.get("evidence")
    if isinstance(evidence,list):
        evidence_ids=[item.get("evidence_id") for item in evidence if isinstance(item,dict)]
        if len(evidence_ids)!=len(evidence) or len(set(evidence_ids))!=len(evidence_ids): errors.append("recovery_drill_evidence_ids_must_be_distinct")
    result_pass=(not errors and record.get("package_verification_passed") is True
        and record.get("offline_reconciliation_passed") is True
        and record.get("custody_package_sha256")==record.get("restored_package_sha256")
        and record.get("expected_roster_sha256")==record.get("restored_roster_sha256")
        and record.get("discrepancies")==[])
    record["result"]="passed" if result_pass else "failed"
    if errors:
        raise ValueError(";".join(errors))
    record["drill_sha256"]=hashlib.sha256(_canonical(record)).hexdigest()
    _validate(record)
    return record

def prepare_drill_claims(claims:dict,package_path:Path,package_sha256:str,roster_path:Path,reconciliation_path:Path)->dict:
    from scripts.provider_audit_roster_provenance import verify_custody_package
    package=verify_custody_package(package_path,package_sha256,roster_path)
    reconciliation_raw=read_file(reconciliation_path,4*1024*1024)
    reconciliation=decode_unique_json(reconciliation_raw.decode("utf-8"))
    if (not isinstance(reconciliation,dict)
        or reconciliation.get("schema")!="aetherstack.provider-audit-operator-review-reconciliation/1"
        or reconciliation.get("roster_provenance_verified") is not True
        or reconciliation.get("roster_custody_package_sha256")!=package_sha256
        or reconciliation.get("roster_provenance_sha256")!=package["latest_provenance_sha256"]
        or reconciliation.get("roster_latest_custody_key_id")!=package["latest_custody_key_id"]
        or reconciliation.get("production_access_granted") is not False):
        raise ValueError("offline_reconciliation_report_does_not_verify_restored_custody_package")
    package_raw=read_file(package_path,4*1024*1024); roster_raw=read_file(roster_path,64*1024)
    result=dict(claims)
    if result.get("custody_package_sha256") not in (None,package_sha256):
        raise ValueError("claimed_custody_package_digest_mismatch")
    if result.get("expected_roster_sha256") not in (None,package["current_roster_sha256"]):
        raise ValueError("claimed_expected_roster_digest_mismatch")
    result.update({"custody_package_sha256":package_sha256,
        "restored_package_sha256":hashlib.sha256(package_raw).hexdigest(),
        "expected_roster_sha256":package["current_roster_sha256"],
        "restored_roster_sha256":hashlib.sha256(roster_raw).hexdigest(),
        "package_verification_passed":True,"offline_reconciliation_passed":True})
    evidence=list(result.get("evidence",[]))
    required_evidence=[{"evidence_id":"restored-custody-package","sha256":hashlib.sha256(package_raw).hexdigest()},
        {"evidence_id":"offline-reconciliation-report","sha256":hashlib.sha256(reconciliation_raw).hexdigest()}]
    for item in required_evidence:
        existing=next((entry for entry in evidence if isinstance(entry,dict) and entry.get("evidence_id")==item["evidence_id"]),None)
        if existing is not None and existing.get("sha256")!=item["sha256"]:
            raise ValueError("recovery_drill_evidence_digest_mismatch")
        if existing is None: evidence.append(item)
    result["evidence"]=evidence
    return result

def sign_drill(record_path:Path,private_key_path:Path,*,signer_id:str,signer_role:str)->dict:
    record=decode_unique_json(read_file(record_path,MAX_DRILL_BYTES).decode("utf-8")); _validate(record)
    if record["drill_sha256"]!=hashlib.sha256(_canonical({k:v for k,v in record.items() if k!="drill_sha256"})).hexdigest():
        raise ValueError("recovery_drill_digest_mismatch")
    expected_id=record["primary_custodian_id"] if signer_role=="primary_custodian" else record["witness_custodian_id"] if signer_role=="witness_custodian" else None
    if expected_id is None or signer_id!=expected_id: raise ValueError("recovery_drill_signer_role_identity_mismatch")
    private=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(private,Ed25519PrivateKey): raise ValueError("recovery_drill_requires_ed25519_private_key")
    return {"schema":"aetherstack.provider-audit-roster-recovery-drill-signature/1","algorithm":"Ed25519",
        "drill_sha256":record["drill_sha256"],"signer_id":signer_id,"signer_role":signer_role,
        "key_id":_key_id(private.public_key()),"signature_base64":base64.b64encode(private.sign(DOMAIN+record["drill_sha256"].encode())).decode()}

def verify_drill(record_path:Path,signatures:list[tuple[Path,Path,str]],*,expected_roles:tuple[str,str])->dict:
    record_raw=read_file(record_path,MAX_DRILL_BYTES); record=decode_unique_json(record_raw.decode("utf-8")); _validate(record)
    body={k:v for k,v in record.items() if k!="drill_sha256"}
    if hashlib.sha256(_canonical(body)).hexdigest()!=record["drill_sha256"]: raise ValueError("recovery_drill_digest_mismatch")
    expected_result="passed" if (record["package_verification_passed"] is True
        and record["offline_reconciliation_passed"] is True
        and record["custody_package_sha256"]==record["restored_package_sha256"]
        and record["expected_roster_sha256"]==record["restored_roster_sha256"]
        and not record["discrepancies"]) else "failed"
    if record["result"]!=expected_result: raise ValueError("recovery_drill_result_claim_mismatch")
    verified=[]; keys=set(); roles=set()
    for signature_path,public_path,pin in signatures:
        envelope=decode_unique_json(read_file(signature_path,MAX_DRILL_BYTES).decode("utf-8"))
        if not isinstance(envelope,dict) or set(envelope)!={"schema","algorithm","drill_sha256","signer_id","signer_role","key_id","signature_base64"}:
            raise ValueError("recovery_drill_signature_envelope_invalid")
        public=serialization.load_pem_public_key(read_file(public_path,MAX_KEY_BYTES))
        if not isinstance(public,Ed25519PublicKey): raise ValueError("recovery_drill_requires_ed25519_public_key")
        key_id=_key_id(public)
        if not re.fullmatch(r"[0-9a-f]{64}",pin) or key_id!=pin: raise ValueError("recovery_drill_external_key_pin_mismatch")
        if (envelope.get("schema")!="aetherstack.provider-audit-roster-recovery-drill-signature/1"
            or envelope.get("algorithm")!="Ed25519" or envelope.get("drill_sha256")!=record["drill_sha256"]
            or envelope.get("key_id")!=key_id): raise ValueError("recovery_drill_signature_envelope_mismatch")
        role=envelope.get("signer_role"); signer_id=envelope.get("signer_id")
        expected_id=record["primary_custodian_id"] if role=="primary_custodian" else record["witness_custodian_id"] if role=="witness_custodian" else None
        if role not in expected_roles or signer_id!=expected_id or role in roles or key_id in keys:
            raise ValueError("recovery_drill_custodians_or_keys_not_distinct")
        try: public.verify(base64.b64decode(envelope["signature_base64"],validate=True),DOMAIN+record["drill_sha256"].encode())
        except Exception: raise ValueError("recovery_drill_signature_invalid") from None
        roles.add(role); keys.add(key_id); verified.append({"signer_id":signer_id,"signer_role":role,"key_id":key_id})
    if roles!=set(expected_roles): raise ValueError("recovery_drill_requires_primary_and_witness_signatures")
    return {"signature_claims_verified":True,"drill_sha256":record["drill_sha256"],"result":record["result"],
      "custodian_signatures":sorted(verified,key=lambda item:item["signer_role"]),
      "custody_package_sha256":record["custody_package_sha256"],
      "expected_roster_sha256":record["expected_roster_sha256"],
      "restored_package_sha256":record["restored_package_sha256"],
      "restored_roster_sha256":record["restored_roster_sha256"],
      "production_access_granted":False,"operator_observation_independently_verified":False}

def _write(path:Path,value):
    from scripts.safe_artifact import atomic_create_artifact
    atomic_create_artifact(path,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)

def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest="command",required=True)
    create=sub.add_parser("create"); create.add_argument("claims",type=Path); create.add_argument("--custody-package",required=True,type=Path); create.add_argument("--custody-package-sha256",required=True); create.add_argument("--roster",required=True,type=Path); create.add_argument("--reconciliation-report",required=True,type=Path); create.add_argument("--output",required=True,type=Path)
    sign=sub.add_parser("sign"); sign.add_argument("record",type=Path); sign.add_argument("--private-key",required=True,type=Path); sign.add_argument("--signer-id",required=True); sign.add_argument("--signer-role",required=True,choices=("primary_custodian","witness_custodian")); sign.add_argument("--output",required=True,type=Path)
    verify=sub.add_parser("verify"); verify.add_argument("record",type=Path)
    for role in ("primary","witness"):
        verify.add_argument(f"--{role}-signature",required=True,type=Path); verify.add_argument(f"--{role}-public-key",required=True,type=Path); verify.add_argument(f"--{role}-key-sha256",required=True)
    args=parser.parse_args(argv)
    try:
        if args.command=="create":
            claims=decode_unique_json(read_file(args.claims,MAX_DRILL_BYTES).decode("utf-8"))
            claims=prepare_drill_claims(claims,args.custody_package,args.custody_package_sha256,args.roster,args.reconciliation_report)
            value=create_drill(claims); _write(args.output,value)
            result={"created":True,"drill_sha256":value["drill_sha256"],"result":value["result"],"production_access_granted":False}
        elif args.command=="sign":
            value=sign_drill(args.record,args.private_key,signer_id=args.signer_id,signer_role=args.signer_role); _write(args.output,value)
            result={"signed":True,"key_id":value["key_id"],"drill_sha256":value["drill_sha256"]}
        else:
            signatures=[(args.primary_signature,args.primary_public_key,args.primary_key_sha256),
              (args.witness_signature,args.witness_public_key,args.witness_key_sha256)]
            result=verify_drill(args.record,signatures,expected_roles=("primary_custodian","witness_custodian"))
        print(json.dumps(result,sort_keys=True)); return 0
    except Exception as exc:
        print(json.dumps({"valid":False,"error":str(exc),"production_access_granted":False},sort_keys=True)); return 2
if __name__=="__main__": raise SystemExit(main())
