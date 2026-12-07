#!/usr/bin/env python3
"""Create and verify operator-signed OIDC reviewer-roster provenance chains."""
from __future__ import annotations
import argparse, base64, hashlib, json, re, sys
from datetime import datetime, timezone
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_KEY_BYTES
from services.common.strict_json import decode_unique_json
from jsonschema import Draft202012Validator, FormatChecker

DOMAIN=b"aetherstack-provider-audit-oidc-roster-provenance-v1\0"
HANDOFF_DOMAIN=b"aetherstack-provider-audit-oidc-roster-custody-handoff-v1\0"
MAX_CHAIN_BYTES=2*1024*1024

def _key_id(key)->str:
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()

def _digest(record:dict)->str:
    body={key:value for key,value in record.items() if key!="provenance_sha256"}
    return hashlib.sha256(json.dumps(body,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

def _canonical(value)->bytes:
    return (json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode("utf-8")

def _load_roster(path:Path)->tuple[dict,str]:
    raw=read_file(path,64*1024); roster=decode_unique_json(raw.decode("utf-8"))
    observed=hashlib.sha256(raw).hexdigest()
    if not isinstance(roster,dict) or roster.get("schema")!="aetherstack.provider-audit-oidc-review-roster/1":
        raise ValueError("invalid_oidc_reviewer_roster")
    schema=decode_unique_json((ROOT/"vision/schemas/provider-audit-oidc-review-roster-v1.schema.json").read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(roster)
    return roster,observed

def create_provenance(roster_path:Path,private_key_path:Path,custodian_id:str,previous_chain_path:Path|None=None,previous_private_key_path:Path|None=None)->dict:
    if not isinstance(custodian_id,str) or not custodian_id.strip() or len(custodian_id)>200:
        raise ValueError("roster_provenance_custodian_id_invalid")
    roster,roster_sha=_load_roster(roster_path)
    private=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(private,Ed25519PrivateKey): raise ValueError("roster_provenance_requires_ed25519_private_key")
    key_id=_key_id(private.public_key()); chain=[]; previous_key=None
    if previous_chain_path:
        chain=decode_unique_json(read_file(previous_chain_path,MAX_CHAIN_BYTES).decode("utf-8"))
        if not isinstance(chain,list) or not chain: raise ValueError("previous_roster_provenance_chain_invalid")
        root_public=serialization.load_pem_public_key(chain[0]["custody_public_key_pem"].encode())
        if not isinstance(root_public,Ed25519PublicKey): raise ValueError("roster_provenance_requires_ed25519_public_key")
        root_key_id=_key_id(root_public)
        verify_chain(chain,root_public,root_key_id)
        previous=chain[-1]["provenance"]["provenance_sha256"]
        previous_key=serialization.load_pem_private_key(read_file(previous_private_key_path,MAX_KEY_BYTES),password=None) if previous_private_key_path else None
        if not isinstance(previous_key,Ed25519PrivateKey) or _key_id(previous_key.public_key())!=chain[-1]["provenance"]["custody_key_id"]:
            raise ValueError("previous_roster_custody_key_required_for_handoff")
        if roster_sha==chain[-1]["provenance"]["roster_sha256"]: raise ValueError("roster_rotation_digest_unchanged")
    else: previous=None
    now=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
    record={"schema":"aetherstack.provider-audit-oidc-roster-provenance/2",
      "roster_sha256":roster_sha,"roster_id":roster.get("roster_id"),"issuer":roster.get("issuer"),
      "audience":roster.get("audience"),"custodian_id":custodian_id,"custody_key_id":key_id,
      "issued_at":now,"previous_provenance_sha256":previous,
      "previous_custody_key_id":chain[-1]["provenance"]["custody_key_id"] if chain else None}
    record["provenance_sha256"]=_digest(record)
    from jsonschema import Draft202012Validator, FormatChecker
    schema=decode_unique_json((ROOT/"vision/schemas/provider-audit-oidc-roster-provenance-v2.schema.json").read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(record)
    signature=private.sign(DOMAIN+record["provenance_sha256"].encode())
    handoff=previous_key.sign(HANDOFF_DOMAIN+record["provenance_sha256"].encode()) if previous_key else None
    public_pem=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    envelope={"provenance":record,"custody_public_key_pem":public_pem,
      "signature_base64":base64.b64encode(signature).decode(),
      "handoff_signature_base64":base64.b64encode(handoff).decode() if handoff else None}
    chain.append(envelope)
    return chain

def verify_chain(chain,public_key:Ed25519PublicKey,expected_key_sha256:str,*,roster_path:Path|None=None,expected_roster_sha256:str|None=None)->dict:
    if not re.fullmatch(r"[0-9a-f]{64}",expected_key_sha256) or _key_id(public_key)!=expected_key_sha256:
        raise ValueError("roster_provenance_trust_key_pin_mismatch")
    if not isinstance(chain,list) or not chain: raise ValueError("roster_provenance_chain_empty")
    previous=None; previous_roster=None; previous_issued=None; previous_key_id=None; trusted_key=public_key
    from jsonschema import Draft202012Validator, FormatChecker
    schema=decode_unique_json((ROOT/"vision/schemas/provider-audit-oidc-roster-provenance-v2.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    for entry in chain:
        if not isinstance(entry,dict) or set(entry)!={"provenance","custody_public_key_pem","signature_base64","handoff_signature_base64"}:
            raise ValueError("roster_provenance_envelope_invalid")
        record=entry.get("provenance",{}) if isinstance(entry,dict) else {}
        Draft202012Validator(schema,format_checker=FormatChecker()).validate(record)
        signer=serialization.load_pem_public_key(entry["custody_public_key_pem"].encode())
        if not isinstance(signer,Ed25519PublicKey): raise ValueError("roster_provenance_requires_ed25519_public_key")
        signer_id=_key_id(signer)
        if (record.get("schema")!="aetherstack.provider-audit-oidc-roster-provenance/2"
            or record.get("custody_key_id")!=signer_id
            or record.get("previous_provenance_sha256")!=previous
            or record.get("previous_custody_key_id")!=previous_key_id
            or not re.fullmatch(r"[0-9a-f]{64}",str(record.get("roster_sha256","")))
            or not isinstance(record.get("roster_id"),str) or not record["roster_id"]
            or not isinstance(record.get("custodian_id"),str) or not record["custodian_id"]
            or not isinstance(record.get("issuer"),str) or not record["issuer"].startswith("https://")
            or not isinstance(record.get("audience"),str) or not record["audience"]
            or (previous_roster is not None and record["roster_sha256"]==previous_roster)
            or record.get("provenance_sha256")!=_digest(record)):
            raise ValueError("roster_provenance_chain_link_invalid")
        try: signer.verify(base64.b64decode(entry["signature_base64"],validate=True),DOMAIN+record["provenance_sha256"].encode())
        except Exception: raise ValueError("roster_provenance_signature_invalid") from None
        if previous is None:
            if signer_id!=expected_key_sha256 or entry.get("handoff_signature_base64") is not None:
                raise ValueError("roster_provenance_root_key_pin_or_handoff_invalid")
        else:
            try: trusted_key.verify(base64.b64decode(entry["handoff_signature_base64"],validate=True),HANDOFF_DOMAIN+record["provenance_sha256"].encode())
            except Exception: raise ValueError("roster_provenance_key_handoff_signature_invalid") from None
        try:
            issued=datetime.fromisoformat(record["issued_at"].replace("Z","+00:00"))
        except Exception: raise ValueError("roster_provenance_timestamp_invalid") from None
        if issued.utcoffset() is None or (previous_issued is not None and issued<=previous_issued): raise ValueError("roster_provenance_timestamp_invalid")
        previous=record["provenance_sha256"]
        previous_roster=record["roster_sha256"]; previous_issued=issued
        previous_key_id=signer_id; trusted_key=signer
    latest=chain[-1]["provenance"]
    if expected_roster_sha256 and latest["roster_sha256"]!=expected_roster_sha256:
        raise ValueError("roster_provenance_current_digest_mismatch")
    if roster_path:
        roster,observed=_load_roster(roster_path)
        if (observed!=latest["roster_sha256"] or roster.get("roster_id")!=latest["roster_id"]
            or roster.get("issuer")!=latest["issuer"] or roster.get("audience")!=latest["audience"]):
            raise ValueError("roster_provenance_does_not_match_roster_file")
    return {"valid":True,"provenance_count":len(chain),"latest_provenance_sha256":previous,
      "roster_sha256":latest["roster_sha256"],"root_custody_key_id":expected_key_sha256,
      "latest_custody_key_id":latest["custody_key_id"],
      "trust_key_pin_origin_independently_verified":False}

def create_custody_package(chain_path:Path,root_public_key_path:Path,roster_path:Path)->tuple[dict,str]:
    chain=decode_unique_json(read_file(chain_path,MAX_CHAIN_BYTES).decode("utf-8"))
    public=serialization.load_pem_public_key(read_file(root_public_key_path,MAX_KEY_BYTES))
    if not isinstance(public,Ed25519PublicKey): raise ValueError("roster_provenance_requires_ed25519_public_key")
    root_id=_key_id(public)
    report=verify_chain(chain,public,root_id,roster_path=roster_path)
    public_pem=public.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    package={"schema":"aetherstack.provider-audit-roster-custody-package/1",
      "root_custody_key_id":root_id,"root_public_key_pem":public_pem,
      "current_roster_sha256":report["roster_sha256"],
      "latest_provenance_sha256":report["latest_provenance_sha256"],
      "provenance_chain_sha256":hashlib.sha256(_canonical(chain)).hexdigest(),"provenance_chain":chain,
      "authorization_changed":False,"production_access_granted":False}
    return package,hashlib.sha256(_canonical(package)).hexdigest()

def verify_custody_package(package_path:Path,expected_package_sha256:str,roster_path:Path)->dict:
    raw=read_file(package_path,4*1024*1024)
    if not re.fullmatch(r"[0-9a-f]{64}",expected_package_sha256) or hashlib.sha256(raw).hexdigest()!=expected_package_sha256:
        raise ValueError("roster_custody_package_external_pin_mismatch")
    package=decode_unique_json(raw.decode("utf-8"))
    from jsonschema import Draft202012Validator
    package_schema=decode_unique_json((ROOT/"vision/schemas/provider-audit-roster-custody-package-v1.schema.json").read_text())
    Draft202012Validator.check_schema(package_schema)
    Draft202012Validator(package_schema).validate(package)
    required={"schema","root_custody_key_id","root_public_key_pem","current_roster_sha256","latest_provenance_sha256","provenance_chain_sha256","provenance_chain","authorization_changed","production_access_granted"}
    if (not isinstance(package,dict) or set(package)!=required or package.get("schema")!="aetherstack.provider-audit-roster-custody-package/1"
        or package.get("authorization_changed") is not False or package.get("production_access_granted") is not False
        or raw!=_canonical(package)):
        raise ValueError("roster_custody_package_invalid")
    chain=package["provenance_chain"]
    if hashlib.sha256(_canonical(chain)).hexdigest()!=package["provenance_chain_sha256"]:
        raise ValueError("roster_custody_package_chain_digest_mismatch")
    public=serialization.load_pem_public_key(package["root_public_key_pem"].encode())
    if not isinstance(public,Ed25519PublicKey): raise ValueError("roster_provenance_requires_ed25519_public_key")
    report=verify_chain(chain,public,package["root_custody_key_id"],roster_path=roster_path,
        expected_roster_sha256=package["current_roster_sha256"])
    if report["latest_provenance_sha256"]!=package["latest_provenance_sha256"]:
        raise ValueError("roster_custody_package_head_digest_mismatch")
    return {"valid":True,"package_sha256":expected_package_sha256,
      "current_roster_sha256":report["roster_sha256"],"latest_provenance_sha256":report["latest_provenance_sha256"],
      "provenance_count":report["provenance_count"],"root_custody_key_id":report["root_custody_key_id"],
      "latest_custody_key_id":report["latest_custody_key_id"],
      "external_package_pin_origin_independently_verified":False}

def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest="command",required=True)
    create=sub.add_parser("create"); create.add_argument("roster",type=Path); create.add_argument("--private-key",required=True,type=Path); create.add_argument("--custodian-id",required=True); create.add_argument("--previous-chain",type=Path); create.add_argument("--previous-private-key",type=Path); create.add_argument("--output",required=True,type=Path)
    verify=sub.add_parser("verify"); verify.add_argument("chain",type=Path); verify.add_argument("--public-key",required=True,type=Path); verify.add_argument("--public-key-sha256",required=True); verify.add_argument("--roster",required=True,type=Path)
    package=sub.add_parser("package"); package.add_argument("chain",type=Path); package.add_argument("--root-public-key",required=True,type=Path); package.add_argument("--roster",required=True,type=Path); package.add_argument("--output",required=True,type=Path)
    check_package=sub.add_parser("verify-package"); check_package.add_argument("package",type=Path); check_package.add_argument("--package-sha256",required=True); check_package.add_argument("--roster",required=True,type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command=="create":
            chain=create_provenance(args.roster,args.private_key,args.custodian_id,args.previous_chain,args.previous_private_key)
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(args.output,(json.dumps(chain,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
            result={"created":True,"provenance_count":len(chain),"latest_provenance_sha256":chain[-1]["provenance"]["provenance_sha256"],"custody_key_id":chain[-1]["provenance"]["custody_key_id"]}
        elif args.command=="verify":
            chain=decode_unique_json(read_file(args.chain,MAX_CHAIN_BYTES).decode("utf-8"))
            public=serialization.load_pem_public_key(read_file(args.public_key,MAX_KEY_BYTES))
            if not isinstance(public,Ed25519PublicKey): raise ValueError("roster_provenance_requires_ed25519_public_key")
            result=verify_chain(chain,public,args.public_key_sha256,roster_path=args.roster)
        elif args.command=="package":
            value,digest=create_custody_package(args.chain,args.root_public_key,args.roster)
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(args.output,_canonical(value),mode=0o600)
            result={"created":True,"package_sha256":digest,"latest_provenance_sha256":value["latest_provenance_sha256"]}
        else:
            result=verify_custody_package(args.package,args.package_sha256,args.roster)
        print(json.dumps(result,sort_keys=True)); return 0
    except Exception as exc:
        print(json.dumps({"valid":False,"error":str(exc)},sort_keys=True)); return 2
if __name__=="__main__": raise SystemExit(main())
