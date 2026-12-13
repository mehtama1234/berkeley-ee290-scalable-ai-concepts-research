import hashlib, json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from scripts.decision_review_recovery_encryption import encrypt_package, decrypt_package
from scripts.decision_review_registry_checkpoint import create_checkpoint, sign_checkpoint, verify_checkpoint
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize


def _pem_private(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
def _pem_public(key):
    return key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
def _ed_entry(key, owner, revoked=False):
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"key_id":hashlib.sha256(der).hexdigest(),"owner":owner,"allowed_artifacts":["decision_review_registry_checkpoint"],"valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":revoked}
def _policy(manifest_id, keys):
    value={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":manifest_id,"issued_at":"2026-12-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":keys}
    return validate_and_canonicalize(json.dumps(value).encode())


def test_recovery_package_encryption_is_recipient_bound_authenticated_and_private(tmp_path):
    source=tmp_path/"plain"; source.mkdir(); (source/"recovery-package.json").write_text('{"fixture":true}')
    recipient=X25519PrivateKey.generate(); recipient_path=tmp_path/"recipient.pem"
    recipient_path.write_bytes(_pem_private(recipient))
    public_path=tmp_path/"recipient.pub"; public_path.write_bytes(_pem_public(recipient.public_key()))
    wrong=X25519PrivateKey.generate(); wrong_path=tmp_path/"wrong.pem"; wrong_path.write_bytes(_pem_private(wrong))
    encrypted=tmp_path/"package.enc"
    report=encrypt_package(source,[public_path],encrypted)
    assert report["encrypted"] is True and encrypted.stat().st_mode & 0o777 == 0o600
    clear=tmp_path/"clear"
    result=decrypt_package(encrypted,recipient_path,clear)
    assert result["decrypted"] and (clear/"recovery-package.json").read_text()=='{"fixture":true}'
    with pytest.raises(ValueError,match="recipient_key_not_authorized"):
        decrypt_package(encrypted,wrong_path,tmp_path/"wrong-clear")
    edited=json.loads(encrypted.read_text()); edited["ciphertext"]=("B" if edited["ciphertext"][0]=="A" else "A")+edited["ciphertext"][1:]
    tampered=tmp_path/"tampered.enc"; tampered.write_text(json.dumps(edited))
    with pytest.raises(Exception): decrypt_package(tampered,recipient_path,tmp_path/"tampered-clear")


def test_checkpoint_signer_rotation_preserves_historical_verification(tmp_path):
    registry=tmp_path/"registry.jsonl"; registry.write_bytes(b"")
    old=Ed25519PrivateKey.generate(); old_manifest=_policy("fixture-old",[_ed_entry(old,"Old Audit Owner")])
    old_policy=tmp_path/"old-policy.json"; old_policy.write_bytes(old_manifest); old_pin=hashlib.sha256(old_manifest).hexdigest()
    old_private=tmp_path/"old-private.pem"; old_private.write_bytes(_pem_private(old))
    old_public=tmp_path/"old-public.pem"; old_public.write_bytes(_pem_public(old.public_key()))
    cp1=tmp_path/"cp1.json"; cp1.write_text(json.dumps(create_checkpoint(registry,"Old Audit Owner",trust_manifest_path=old_policy,trust_manifest_sha256=old_pin)))
    sig1=tmp_path/"sig1.json"; sig1.write_text(json.dumps(sign_checkpoint(cp1,old_private)))
    assert verify_checkpoint(cp1,sig1,old_public,registry,old_policy,old_pin)["valid_checkpoint"]

    new=Ed25519PrivateKey.generate(); new_entry=_ed_entry(new,"New Audit Owner")
    rotated=_policy("fixture-rotated",[_ed_entry(old,"Old Audit Owner",True),new_entry])
    new_policy=tmp_path/"new-policy.json"; new_policy.write_bytes(rotated); new_pin=hashlib.sha256(rotated).hexdigest()
    new_private=tmp_path/"new-private.pem"; new_private.write_bytes(_pem_private(new))
    new_public=tmp_path/"new-public.pem"; new_public.write_bytes(_pem_public(new.public_key()))
    cp2=tmp_path/"cp2.json"
    cp2.write_text(json.dumps(create_checkpoint(registry,"New Audit Owner",trust_manifest_path=new_policy,trust_manifest_sha256=new_pin,
        previous=(cp1,sig1,old_public,old_policy,old_pin))))
    sig2=tmp_path/"sig2.json"; sig2.write_text(json.dumps(sign_checkpoint(cp2,new_private)))
    assert verify_checkpoint(cp2,sig2,new_public,registry,new_policy,new_pin)["valid_checkpoint"]
    assert verify_checkpoint(cp1,sig1,old_public,registry,old_policy,old_pin)["valid_checkpoint"]
    with pytest.raises(ValueError,match="checkpoint_trust_manifest_pin_mismatch"):
        verify_checkpoint(cp1,sig1,old_public,registry,new_policy,new_pin)
