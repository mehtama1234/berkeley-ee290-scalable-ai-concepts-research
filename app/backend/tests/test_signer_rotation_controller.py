import base64, hashlib, json, os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.signer_rotation_controller import (create_decision, sign_decision, consume_intent,
    verify_intent_ledger, create_ledger_checkpoint, verify_ledger_checkpoint, canonical_digest,
    verify_candidate_against_live_workbench)
from scripts.external_audit_retention import create_retention_attestation, verify_retention_attestation
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize

def _put(path,value):
    path.write_text(json.dumps(value,sort_keys=True)); os.chmod(path,0o600); return path

def _valid_candidate(now, exceptions=()):
    gates={"identity":"aetherstack:gate:identity","tenant_isolation":"aetherstack:gate:isolation",
      "audit_retention":"aetherstack:gate:audit","deployment":"aetherstack:gate:deployment","recovery":"aetherstack:gate:recovery"}
    return {"schema":"aetherstack.signer-rotation-release-candidate-evaluation/2","generated_at":now.isoformat(),
      "candidate_decision":"allow","blockers":[],"accepted_exceptions":list(exceptions),"tenant_namespace":"a"*64,
      "handoff_sha256":"b"*64,"handoff_file_sha256":"c"*64,"gate_export_sha256":"d"*64,
      "api_endpoint":"https://workbench.example/api/v1/production-gates","api_origin":"https://workbench.example",
      "verified_gate_summaries":[{"gate_id":gate,"status":"accepted_exception" if gate in exceptions else "satisfied",
        "authorization_role":role,"actor_sub":"synthetic-reviewer","review_scope":"synthetic-scope",
        "expires_at":"2099-01-01T00:00:00Z","evidence_sha256":"b"*64 if gate=="deployment" else "e"*64}
        for gate,role in gates.items()],"external_release_authorized":False,"deployment_triggered":False,
      "production_access_granted":False,"production_readiness":False}

def _signed_candidate(tmp_path, now, exceptions=(), suffix="", *, tenant_namespace=None, controller_fetch_identity=None):
    candidate=_valid_candidate(now,exceptions); key=Ed25519PrivateKey.generate()
    if tenant_namespace is not None: candidate["tenant_namespace"]=tenant_namespace
    if controller_fetch_identity is not None: candidate["controller_fetch_identity"]=controller_fetch_identity
    private=tmp_path/f"evaluator-private{suffix}.pem"; public=tmp_path/f"evaluator-public{suffix}.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(public,0o600)
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    candidate["evaluation_signature"]={"schema":"aetherstack.signer-rotation-candidate-evaluation-signature/1","algorithm":"Ed25519",
      "key_id":hashlib.sha256(der).hexdigest(),"signature_base64":base64.b64encode(key.sign(
        b"aetherstack-signer-rotation-candidate-evaluation-v1\0"+canonical_digest(candidate).encode())).decode()}
    return candidate,public

def _policy(now, evaluator_public):
    return {"schema":"aetherstack.signer-rotation-controller-policy/2","policy_id":"test-policy","version":1,
      "issued_at":(now-timedelta(minutes=1)).isoformat(),"expires_at":(now+timedelta(hours=1)).isoformat(),
      "max_candidate_age_seconds":600,"intent_ttl_seconds":120,"accepted_exception_policy":"deny","allowed_exception_gate_ids":[],
      "candidate_evaluator_public_key_sha256":hashlib.sha256(evaluator_public.read_bytes()).hexdigest()}

def _identity_acceptance():
    return {"valid_receipt":True,"controller_fetch_identity_accepted":True,"status":"verified_current",
      "authorization_changed":False,"production_access_granted":False,"roles":["aetherstack:read"],
      "max_token_lifetime_seconds":300,"receipt_sha256":"f"*64,"service_subject":"svc:aetherstack-controller-prod",
      "reviewer_id":"identity-admin","environment_id":"prod-west","issuer":"https://idp.example/issuer",
      "jwks_url":"https://idp.example/jwks","audience":"aetherstack-workbench","tenant_namespace":"a"*64,
      "revocation_runbook_version":"1.0","revocation_runbook_sha256":"b"*64,"expires_at":"2099-01-01T00:00:00Z"}

def _custody_receipt_files(tmp_path,subject_key,owner="test-custodian"):
    tmp_path.mkdir(parents=True,exist_ok=True)
    reviewer=Ed25519PrivateKey.generate(); reviewer_public=reviewer.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    reviewer_der=reviewer.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    reviewer_id=hashlib.sha256(reviewer_der).hexdigest(); reviewer_path=tmp_path/"custody-reviewer.pub"; reviewer_path.write_bytes(reviewer_public); os.chmod(reviewer_path,0o600)
    manifest={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"custody-fixture",
      "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
      "keys":[{"key_id":reviewer_id,"owner":"Independent Key Reviewer","allowed_artifacts":["operator_key_custody_attestation"],
        "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    manifest_raw=validate_and_canonicalize(json.dumps(manifest).encode()); manifest_path=tmp_path/"custody-trust.json"; manifest_path.write_bytes(manifest_raw); os.chmod(manifest_path,0o600)
    subject_pub=subject_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    subject_der=subject_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    receipt={"schema":"aetherstack.operator-key-custody-attestation/1","receipt_id":"custody-retention-001",
      "attestor_id":"Independent Key Reviewer","attestor_role":"Independent Pin Witness","attested_at":"2026-12-06T00:00:00Z",
      "key_owner_id":owner,"key_id":hashlib.sha256(subject_der).hexdigest(),"key_algorithm":"Ed25519",
      "public_key_sha256":hashlib.sha256(subject_pub).hexdigest(),"provenance_method":"organization_hsm",
      "custody_scope":"external audit retention attestor key","access_review_reference":"review://access/test-custodian",
      "valid_until":"2098-01-01T00:00:00Z","trust_manifest_sha256":hashlib.sha256(manifest_raw).hexdigest()}
    receipt["receipt_sha256"]=canonical_digest(receipt)
    message=f"aetherstack-external-governance-receipt-v1\0operator_key_custody_attestation\0{receipt['receipt_sha256']}".encode()
    sig={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
      "artifact_kind":"operator_key_custody_attestation","artifact_sha256":receipt["receipt_sha256"],"key_id":reviewer_id,
      "signature_base64":base64.b64encode(reviewer.sign(message)).decode()}
    receipt_path=_put(tmp_path/"custody-receipt.json",receipt); sig_path=_put(tmp_path/"custody-receipt-signature.json",sig)
    return receipt_path,sig_path,reviewer_path,manifest_path,hashlib.sha256(manifest_raw).hexdigest()

def test_signed_release_intent_is_bound_and_consumed_once(tmp_path):
    now=datetime.now(timezone.utc)
    candidate,evaluator_public=_signed_candidate(tmp_path,now)
    policy=_policy(now,evaluator_public)
    pp=_put(tmp_path/"policy.json",policy); cp=_put(tmp_path/"candidate.json",candidate); pin=hashlib.sha256(pp.read_bytes()).hexdigest()
    decision=create_decision(cp,pp,pin,"test-controller","synthetic test intent",evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now); dp=_put(tmp_path/"decision.json",decision)
    assert decision["controller_identity_acceptance_sha256"]=="f"*64
    key=Ed25519PrivateKey.generate(); private=tmp_path/"private.pem"; public=tmp_path/"public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)); os.chmod(private,0o600); os.chmod(public,0o600)
    sp=_put(tmp_path/"signature.json",sign_decision(dp,private)); ledger=tmp_path/"ledger.jsonl"
    mismatched={**_identity_acceptance(),"receipt_sha256":"0"*64}
    with pytest.raises(ValueError,match="controller_identity_acceptance_decision_binding_mismatch"):
        consume_intent(dp,sp,public,hashlib.sha256(public.read_bytes()).hexdigest(),pp,pin,cp,tmp_path/"wrong-identity-ledger.jsonl",
          evaluator_public_key_path=evaluator_public,controller_identity_verifier=lambda:mismatched,
          live_candidate_verifier=lambda _candidate,_acceptance:None,now=now)
    def consume(): return consume_intent(dp,sp,public,hashlib.sha256(public.read_bytes()).hexdigest(),pp,pin,cp,ledger,evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(consume) for _ in range(2)]
        results=[]; failures=[]
        for future in futures:
            try: results.append(future.result())
            except ValueError as exc: failures.append(str(exc))
    assert len(results)==1 and failures==["controller_intent_already_consumed"]
    result=results[0]
    assert result["intent_consumed"] is True and result["external_release_authorized"] is False and result["deployment_triggered"] is False
    assert verify_intent_ledger(ledger)["entry_count"]==1
    with pytest.raises(ValueError,match="already_consumed"):
        consume_intent(dp,sp,public,hashlib.sha256(public.read_bytes()).hexdigest(),pp,pin,cp,ledger,evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)

def test_live_workbench_fetch_requires_exact_accepted_controller_identity(tmp_path,monkeypatch):
    import scripts.evaluate_signer_rotation_release_candidate as evaluator
    acceptance=_identity_acceptance()
    handoff=tmp_path/"synthetic-handoff.json"; handoff.write_text("{}")
    raw=b'{"synthetic":true}'
    namespace=acceptance["tenant_namespace"]
    observed={"subject":acceptance["service_subject"],"tenant_namespace":namespace,
      "issuer":acceptance["issuer"],"audience":acceptance["audience"],
      "roles":["aetherstack:read"],"token_lifetime_seconds":299}
    fresh={"controller_fetch_identity":observed,"tenant_namespace":namespace,"candidate_decision":"deny"}
    monkeypatch.setattr(evaluator,"fetch_gate_export",lambda *_args,**_kwargs:
      (raw,"https://workbench.example/api/v1/production-gates","https://workbench.example"))
    calls=[]
    def recompute(path,gate_export,tenant_id,**kwargs):
        calls.append((path,gate_export,tenant_id,kwargs))
        return fresh
    monkeypatch.setattr(evaluator,"evaluate_candidate",recompute)
    result=verify_candidate_against_live_workbench(fresh,handoff_path=handoff,
      api_url="https://workbench.example",tenant_id="synthetic-tenant",bearer_token="synthetic-secret",
      identity_acceptance=acceptance)
    assert result["tenant_namespace"]==namespace
    assert result["live_gate_export_sha256"]==hashlib.sha256(raw).hexdigest()
    assert calls==[(handoff,raw,"synthetic-tenant",{
      "api_endpoint":"https://workbench.example/api/v1/production-gates",
      "api_origin":"https://workbench.example"})]

    for key,value in (("subject","svc:other"),("issuer","https://other-idp.example/issuer"),
                      ("audience","wrong-audience"),("tenant_namespace","f"*64),
                      ("roles",["aetherstack:read","aetherstack:write"]),
                      ("token_lifetime_seconds",301)):
        bad={**fresh,"controller_fetch_identity":{**observed,key:value}}
        monkeypatch.setattr(evaluator,"evaluate_candidate",lambda *_args, report=bad,**_kwargs:report)
        with pytest.raises(ValueError,match="controller_fetch_token_identity_does_not_match_acceptance|controller_fetch_token_lifetime_does_not_match_acceptance"):
            verify_candidate_against_live_workbench(bad,handoff_path=handoff,
              api_url="https://workbench.example",tenant_id="synthetic-tenant",bearer_token="synthetic-secret",
              identity_acceptance=acceptance)

def test_policy_pin_and_candidate_bytes_are_mandatory(tmp_path):
    now=datetime.now(timezone.utc)
    _,evaluator_public=_signed_candidate(tmp_path,now)
    policy=_policy(now,evaluator_public)
    candidate={"schema":"aetherstack.signer-rotation-release-candidate-evaluation/2","generated_at":now.isoformat(),"candidate_decision":"allow","blockers":[],"accepted_exceptions":[],"tenant_namespace":"a"*64,"handoff_sha256":"b"*64}
    pp=_put(tmp_path/"p.json",policy); cp=_put(tmp_path/"c.json",candidate)
    with pytest.raises(ValueError,match="policy_pin_mismatch"):
        create_decision(cp,pp,"0"*64,"controller","reason",evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)

def test_accepted_exceptions_fail_closed_without_policy_allowlist(tmp_path):
    now=datetime.now(timezone.utc)
    candidate,evaluator_public=_signed_candidate(tmp_path,now,["recovery"])
    policy=_policy(now,evaluator_public)
    pp=_put(tmp_path/"p.json",policy); cp=_put(tmp_path/"c.json",candidate); pin=hashlib.sha256(pp.read_bytes()).hexdigest()
    result=create_decision(cp,pp,pin,"controller","exception denied",evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)
    assert result["decision"]=="deny"

def test_controller_rejects_allow_candidate_without_full_gate_provenance(tmp_path):
    now=datetime.now(timezone.utc)
    _,evaluator_public=_signed_candidate(tmp_path,now)
    policy=_policy(now,evaluator_public)
    candidate={"schema":"aetherstack.signer-rotation-release-candidate-evaluation/2","generated_at":now.isoformat(),
      "candidate_decision":"allow","blockers":[],"accepted_exceptions":[],"tenant_namespace":"a"*64,
      "handoff_sha256":"b"*64,"external_release_authorized":False,"deployment_triggered":False,
      "production_access_granted":False,"production_readiness":False}
    pp=_put(tmp_path/"p.json",policy); cp=_put(tmp_path/"c.json",candidate)
    with pytest.raises(ValueError,match="provenance_invalid|summary_incomplete"):
        create_decision(cp,pp,hashlib.sha256(pp.read_bytes()).hexdigest(),"controller","reason",evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)

@pytest.mark.parametrize("mutation,error",[("scope","scope_mismatch"),("expiry","summary_invalid")])
def test_controller_rejects_inconsistent_candidate_gate_summaries(tmp_path,mutation,error):
    now=datetime.now(timezone.utc)
    candidate,evaluator_public=_signed_candidate(tmp_path,now)
    policy=_policy(now,evaluator_public)
    if mutation=="scope": candidate["verified_gate_summaries"][-1]["review_scope"]="different-scope"
    else: candidate["verified_gate_summaries"][-1]["expires_at"]="not-a-time"
    pp=_put(tmp_path/"p.json",policy); cp=_put(tmp_path/"c.json",candidate)
    with pytest.raises(ValueError,match=error):
        create_decision(cp,pp,hashlib.sha256(pp.read_bytes()).hexdigest(),"controller","reason",evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)

@pytest.mark.parametrize("failure,error",[("signature","signature_invalid"),("key_pin","public_key_pin_mismatch")])
def test_controller_requires_pinned_evaluator_signature(tmp_path,failure,error):
    now=datetime.now(timezone.utc)
    candidate,evaluator_public=_signed_candidate(tmp_path,now)
    policy=_policy(now,evaluator_public)
    if failure=="signature": candidate["evaluation_signature"]["signature_base64"]="AAAA"
    else: policy["candidate_evaluator_public_key_sha256"]="0"*64
    pp=_put(tmp_path/"p.json",policy); cp=_put(tmp_path/"c.json",candidate)
    with pytest.raises(ValueError,match=error):
        create_decision(cp,pp,hashlib.sha256(pp.read_bytes()).hexdigest(),"controller","reason",evaluator_public_key_path=evaluator_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)

def test_evaluator_key_rotation_requires_successor_policy_pin(tmp_path):
    now=datetime.now(timezone.utc)
    old_candidate,old_public=_signed_candidate(tmp_path,now,suffix="-old")
    old_policy=_policy(now,old_public)
    old_policy_path=_put(tmp_path/"policy-v1.json",old_policy)
    old_candidate_path=_put(tmp_path/"candidate-v1.json",old_candidate)
    old_result=create_decision(old_candidate_path,old_policy_path,hashlib.sha256(old_policy_path.read_bytes()).hexdigest(),
      "controller","old evaluator key approved",evaluator_public_key_path=old_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)
    assert old_result["decision"]=="allow"

    new_candidate,new_public=_signed_candidate(tmp_path,now,suffix="-new")
    successor_policy={**_policy(now,new_public),"policy_id":"test-policy-successor","version":2}
    successor_path=_put(tmp_path/"policy-v2.json",successor_policy)
    successor_candidate_path=_put(tmp_path/"candidate-v2.json",new_candidate)
    successor_pin=hashlib.sha256(successor_path.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match="candidate_evaluator_public_key_pin_mismatch"):
        create_decision(old_candidate_path,successor_path,successor_pin,"controller","old key is retired",
          evaluator_public_key_path=old_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)
    new_result=create_decision(successor_candidate_path,successor_path,successor_pin,"controller","successor key approved",
      evaluator_public_key_path=new_public,controller_identity_verifier=_identity_acceptance,live_candidate_verifier=lambda _candidate,_acceptance: None,now=now)
    assert new_result["decision"]=="allow" and new_result["policy_version"]==2

def test_offline_ledger_verifier_detects_rewritten_chain(tmp_path):
    ledger=tmp_path/"ledger.jsonl"; ledger.write_text('{"entry_sha256":"bad"}\n'); os.chmod(ledger,0o600)
    with pytest.raises(ValueError,match="entry_invalid|chain_invalid"):
        verify_intent_ledger(ledger)

def test_independently_signed_checkpoint_binds_exact_ledger_history(tmp_path):
    ledger=tmp_path/"ledger.jsonl"; ledger.touch(); os.chmod(ledger,0o600)
    item={"sequence":1,"intent_id":"intent-1","decision_sha256":"a"*64,"consumed_at":"2026-12-06T00:00:00Z","previous_entry_sha256":"0"*64}
    item["entry_sha256"]=canonical_digest(item)
    ledger.write_text(json.dumps(item,sort_keys=True,separators=(",",":"))+"\n")
    key=Ed25519PrivateKey.generate(); private=tmp_path/"auditor-private.pem"; public=tmp_path/"auditor-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(public,0o600)
    checkpoint=create_ledger_checkpoint(ledger,"synthetic-custodian",private); cp=_put(tmp_path/"checkpoint.json",checkpoint)
    verified=verify_ledger_checkpoint(cp,ledger,public,hashlib.sha256(public.read_bytes()).hexdigest())
    assert verified["valid_checkpoint"] is True and verified["entry_count"]==1
    assert verified["external_anchor_independently_observed"] is False
    original_bytes=ledger.read_bytes(); ledger.write_bytes(b"")
    with pytest.raises(ValueError,match="does_not_match_history"):
        verify_ledger_checkpoint(cp,ledger,public,hashlib.sha256(public.read_bytes()).hexdigest())
    ledger.write_bytes(original_bytes)
    second={"sequence":2,"intent_id":"intent-2","decision_sha256":"b"*64,"consumed_at":"2026-12-06T00:01:00Z","previous_entry_sha256":item["entry_sha256"]}
    second["entry_sha256"]=canonical_digest(second)
    with ledger.open("a") as stream: stream.write(json.dumps(second,sort_keys=True,separators=(",",":"))+"\n")
    extended=verify_ledger_checkpoint(cp,ledger,public,hashlib.sha256(public.read_bytes()).hexdigest())
    assert extended["valid_checkpoint"] is True and extended["ledger_has_appends"] is True
    assert extended["entry_count"]==1 and extended["current_ledger_entry_count"]==2
    forked_first={k:v for k,v in item.items() if k!="entry_sha256"}; forked_first["consumed_at"]="2026-12-06T00:02:00Z"
    forked_first["entry_sha256"]=canonical_digest(forked_first)
    forked_second={k:v for k,v in second.items() if k not in {"entry_sha256","previous_entry_sha256"}}
    forked_second["previous_entry_sha256"]=forked_first["entry_sha256"]
    forked_second["entry_sha256"]=canonical_digest(forked_second)
    ledger.write_text("\n".join(json.dumps(e,sort_keys=True,separators=(",",":")) for e in (forked_first,forked_second))+"\n")
    with pytest.raises(ValueError,match="does_not_match_history"):
        verify_ledger_checkpoint(cp,ledger,public,hashlib.sha256(public.read_bytes()).hexdigest())

def test_signed_checkpoint_rejects_wrong_independent_key_pin(tmp_path):
    ledger=tmp_path/"ledger.jsonl"; ledger.touch(); os.chmod(ledger,0o600)
    key=Ed25519PrivateKey.generate(); private=tmp_path/"priv.pem"; pub=tmp_path/"pub.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    pub.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(pub,0o600)
    cp=_put(tmp_path/"cp.json",create_ledger_checkpoint(ledger,"custodian",private))
    with pytest.raises(ValueError,match="public_key_pin_mismatch"):
        verify_ledger_checkpoint(cp,ledger,pub,"0"*64)

def test_provider_neutral_retention_receipt_binds_readback_and_receipt_evidence(tmp_path):
    now=datetime.now(timezone.utc)
    ledger=tmp_path/"ledger.jsonl"; ledger.touch(); os.chmod(ledger,0o600)
    checkpoint_key=Ed25519PrivateKey.generate(); custodian_key=Ed25519PrivateKey.generate()
    provider_key=Ed25519PrivateKey.generate()
    checkpoint_private=tmp_path/"checkpoint-private.pem"; checkpoint_public=tmp_path/"checkpoint-public.pem"
    custodian_private=tmp_path/"custodian-private.pem"; custodian_public=tmp_path/"custodian-public.pem"
    provider_public=tmp_path/"provider-public.pem"
    for key,priv,pub in ((checkpoint_key,checkpoint_private,checkpoint_public),(custodian_key,custodian_private,custodian_public)):
        priv.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        pub.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        os.chmod(priv,0o600); os.chmod(pub,0o600)
    provider_public.write_bytes(provider_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)); os.chmod(provider_public,0o600)
    checkpoint=create_ledger_checkpoint(ledger,"synthetic-auditor",checkpoint_private)
    checkpoint_path=_put(tmp_path/"checkpoint.json",checkpoint)
    retrieved=tmp_path/"retrieved.json"; retrieved.write_bytes(checkpoint_path.read_bytes()); os.chmod(retrieved,0o600)
    provider_evidence=tmp_path/"provider-receipt.json"; provider_evidence.write_text('{"receipt":"synthetic"}'); os.chmod(provider_evidence,0o600)
    provider_observation={"schema":"aetherstack.external-audit-provider-readback-observation/1","provider_id":"synthetic-store",
      "external_receipt_id":"receipt-123","object_identity":"object://archive/checkpoint-1",
      "checkpoint_sha256":checkpoint["checkpoint_sha256"],"stored_artifact_sha256":hashlib.sha256(checkpoint_path.read_bytes()).hexdigest(),
      "retention_until":(now+timedelta(days=30)).isoformat(),"observed_at":(now-timedelta(seconds=1)).isoformat(),
      "retrieval_reference":"object://archive/checkpoint-1"}
    from services.audit_retention.provider_adapter import RECEIPT_DOMAIN
    from scripts.decision_review_registry_checkpoint import canonical_digest
    provider_observation["receipt_sha256"]=canonical_digest(provider_observation)
    provider_der=provider_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    provider_observation["signature"]={"schema":"aetherstack.external-audit-provider-retention-signature/1","algorithm":"Ed25519",
      "key_id":hashlib.sha256(provider_der).hexdigest(),"signature_base64":base64.b64encode(provider_key.sign(RECEIPT_DOMAIN+provider_observation["receipt_sha256"].encode())).decode()}
    observation_path=_put(tmp_path/"provider-observation.json",provider_observation)
    checkpoint_pin=hashlib.sha256(checkpoint_public.read_bytes()).hexdigest()
    provider_pin=hashlib.sha256(provider_public.read_bytes()).hexdigest()
    attestation=create_retention_attestation(checkpoint_path,retrieved,provider_evidence,observation_path,checkpoint_public,checkpoint_pin,provider_public,provider_pin,
      "synthetic-store","receipt-123","test-custodian","object://archive/checkpoint-1",
      (now-timedelta(seconds=1)).isoformat(),(now+timedelta(days=30)).isoformat(),custodian_private,now=now)
    att_path=_put(tmp_path/"retention-attestation.json",attestation)
    result=verify_retention_attestation(att_path,checkpoint_path,retrieved,provider_evidence,observation_path,checkpoint_public,checkpoint_pin,provider_public,provider_pin,
      custodian_public,hashlib.sha256(custodian_public.read_bytes()).hexdigest(),now=now)
    assert result["valid_retention_attestation"] is True and result["retention_window_current"] is True
    assert result["provider_receipt_signature_verified"] is True
    assert result["provider_retention_independently_verified"] is False
    assert result["custodian_key_owner_independently_pinned"] is False
    custody=_custody_receipt_files(tmp_path,custodian_key)
    verified_custody=verify_retention_attestation(att_path,checkpoint_path,retrieved,provider_evidence,observation_path,checkpoint_public,checkpoint_pin,provider_public,provider_pin,
      custodian_public,hashlib.sha256(custodian_public.read_bytes()).hexdigest(),custody_receipt_path=custody[0],
      custody_signature_path=custody[1],custody_signer_public_key_path=custody[2],custody_trust_manifest_path=custody[3],
      custody_trust_manifest_sha256=custody[4],now=now)
    assert verified_custody["custodian_key_owner_independently_pinned"] is True
    assert verified_custody["custodian_key_owner_id_claim"]=="test-custodian"
    wrong_owner=_custody_receipt_files(tmp_path/"wrong-owner",custodian_key,owner="someone-else")
    with pytest.raises(ValueError,match="owner_does_not_match"):
        verify_retention_attestation(att_path,checkpoint_path,retrieved,provider_evidence,observation_path,checkpoint_public,checkpoint_pin,provider_public,provider_pin,
          custodian_public,hashlib.sha256(custodian_public.read_bytes()).hexdigest(),custody_receipt_path=wrong_owner[0],
          custody_signature_path=wrong_owner[1],custody_signer_public_key_path=wrong_owner[2],custody_trust_manifest_path=wrong_owner[3],
          custody_trust_manifest_sha256=wrong_owner[4],now=now)
    substituted={**provider_observation,"external_receipt_id":"receipt-substituted"}
    substituted.pop("signature"); substituted.pop("receipt_sha256"); substituted["receipt_sha256"]=canonical_digest(substituted)
    substituted["signature"]={"schema":"aetherstack.external-audit-provider-retention-signature/1","algorithm":"Ed25519",
      "key_id":hashlib.sha256(provider_der).hexdigest(),"signature_base64":base64.b64encode(provider_key.sign(RECEIPT_DOMAIN+substituted["receipt_sha256"].encode())).decode()}
    observation_path.write_text(json.dumps(substituted,sort_keys=True))
    with pytest.raises(ValueError,match="provider_observation_does_not_match"):
        create_retention_attestation(checkpoint_path,retrieved,provider_evidence,observation_path,checkpoint_public,checkpoint_pin,provider_public,provider_pin,
          "synthetic-store","receipt-123","test-custodian","object://archive/checkpoint-1",
          (now-timedelta(seconds=1)).isoformat(),(now+timedelta(days=30)).isoformat(),custodian_private,now=now)
    observation_path.write_text(json.dumps(provider_observation,sort_keys=True))
    provider_evidence.write_text('{"receipt":"changed"}')
    with pytest.raises(ValueError,match="source_binding_mismatch"):
        verify_retention_attestation(att_path,checkpoint_path,retrieved,provider_evidence,observation_path,checkpoint_public,checkpoint_pin,provider_public,provider_pin,
          custodian_public,hashlib.sha256(custodian_public.read_bytes()).hexdigest(),now=now)
