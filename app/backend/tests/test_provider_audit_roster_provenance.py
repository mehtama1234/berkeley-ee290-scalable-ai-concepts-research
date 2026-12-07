import hashlib, json, os
import copy
from pathlib import Path
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.provider_audit_roster_provenance import create_provenance, verify_chain, create_custody_package, verify_custody_package

ROLES=("decision_owner","security_reviewer","identity_reviewer","audit_custodian","data_steward")

def _roster(n):
    return {"schema":"aetherstack.provider-audit-oidc-review-roster/1","roster_id":f"team-roster-{n}",
        "issuer":"https://issuer.example","audience":"aetherstack-workbench",
        "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
        "bindings":[{"reviewer_role":role,"reviewer_id":f"reviewer-{role}","tenant_id":"team-a",
            "subject":f"subject-{role}","role_claim":f"aetherstack:review:{role}"} for role in ROLES]}

def test_signed_roster_provenance_links_rotation_and_checks_trust_pin(tmp_path):
    key=Ed25519PrivateKey.generate(); private=tmp_path/"custody-private.pem"; public=tmp_path/"custody-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(public,0o600)
    key_id=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    roster1=tmp_path/"roster1.json"; roster1.write_text(json.dumps(_roster(1)))
    chain1=create_provenance(roster1,private,"Security Custodian")
    chain_path=tmp_path/"chain.json"; chain_path.write_text(json.dumps(chain1))
    assert verify_chain(chain1,key.public_key(),key_id,roster_path=roster1)["provenance_count"]==1
    roster2=tmp_path/"roster2.json"; roster2.write_text(json.dumps(_roster(2)))
    next_key=Ed25519PrivateKey.generate(); next_private=tmp_path/"custody-next-private.pem"
    next_private.write_bytes(next_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    os.chmod(next_private,0o600)
    with pytest.raises(ValueError,match="previous_roster_custody_key_required_for_handoff"):
        create_provenance(roster2,next_private,"New Custodian",chain_path)
    chain2=create_provenance(roster2,next_private,"New Custodian",chain_path,private)
    result=verify_chain(chain2,key.public_key(),key_id,roster_path=roster2)
    assert result["provenance_count"]==2
    assert result["latest_custody_key_id"]!=key_id
    assert result["trust_key_pin_origin_independently_verified"] is False
    assert chain2[1]["provenance"]["previous_provenance_sha256"]==chain1[0]["provenance"]["provenance_sha256"]
    with pytest.raises(ValueError,match="trust_key_pin_mismatch"):
        verify_chain(chain2,key.public_key(),"0"*64,roster_path=roster2)
    tampered=copy.deepcopy(chain2); tampered[1]["handoff_signature_base64"]="A"*88
    with pytest.raises(ValueError,match="key_handoff_signature_invalid"):
        verify_chain(tampered,key.public_key(),key_id)
    tampered=copy.deepcopy(chain2); tampered[0]["provenance"]["roster_sha256"]="f"*64
    with pytest.raises(ValueError,match="chain_link_invalid"):
        verify_chain(tampered,key.public_key(),key_id)
    chain_path.write_text(json.dumps(chain2))
    package,package_sha=create_custody_package(chain_path,public,roster2)
    package_path=tmp_path/"custody-package.json"
    package_path.write_text(json.dumps(package,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n")
    assert verify_custody_package(package_path,package_sha,roster2)["provenance_count"]==2
    with pytest.raises(ValueError,match="external_pin_mismatch"):
        verify_custody_package(package_path,"0"*64,roster2)
