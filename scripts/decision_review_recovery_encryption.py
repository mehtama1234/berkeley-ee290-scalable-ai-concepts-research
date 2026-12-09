"""Recipient-bound encryption for sensitive decision-review recovery packages."""
from __future__ import annotations
import base64, hashlib, io, json, os, secrets, stat, zipfile
from pathlib import Path, PurePosixPath
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from scripts.decision_review_recovery_package import _validate_relative

MAX_PACKAGE_BYTES = 128 * 1024 * 1024
DOMAIN = b"aetherstack-decision-review-recovery-encryption-v1\0"

def _b64(data: bytes) -> str: return base64.b64encode(data).decode("ascii")
def _unb64(value: str) -> bytes: return base64.b64decode(value, validate=True)
def _key_id(key) -> str:
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()
def _load_public(path: Path) -> X25519PublicKey:
    key=serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(key,X25519PublicKey): raise ValueError("recipient_key_must_be_x25519")
    return key
def _load_private(path: Path) -> X25519PrivateKey:
    key=serialization.load_pem_private_key(path.read_bytes(),password=None)
    if not isinstance(key,X25519PrivateKey): raise ValueError("recipient_key_must_be_x25519")
    return key

def _package_bytes(root: Path) -> bytes:
    root=root.resolve(strict=True); buffer=io.BytesIO(); total=0
    with zipfile.ZipFile(buffer,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_symlink(): raise ValueError("recovery_package_symlink_forbidden")
            if not path.is_file(): continue
            rel=path.relative_to(root).as_posix(); _validate_relative(rel)
            data=path.read_bytes(); total+=len(data)
            if total>MAX_PACKAGE_BYTES: raise ValueError("recovery_package_too_large")
            info=zipfile.ZipInfo(rel); info.external_attr=(stat.S_IFREG|0o600)<<16
            archive.writestr(info,data)
    return buffer.getvalue()

def encrypt_package(root:Path, recipients:list[Path], output:Path)->dict:
    if not recipients: raise ValueError("at_least_one_recipient_required")
    ids=[]; public_keys=[]
    for path in recipients:
        key=_load_public(path); kid=_key_id(key)
        if kid in ids: raise ValueError("duplicate_recipient_key")
        ids.append(kid); public_keys.append((kid,key))
    dek=secrets.token_bytes(32); recipient_entries=[]
    for kid,pub in public_keys:
        ephemeral=X25519PrivateKey.generate(); salt=secrets.token_bytes(16); nonce=secrets.token_bytes(12)
        shared=ephemeral.exchange(pub)
        kek=HKDF(algorithm=hashes.SHA256(),length=32,salt=salt,info=DOMAIN+b"wrap\0"+kid.encode()).derive(shared)
        ep=ephemeral.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        wrapped=AESGCM(kek).encrypt(nonce,dek,DOMAIN+b"recipient\0"+kid.encode())
        recipient_entries.append({"key_id":kid,"ephemeral_public_key":_b64(ep),"salt":_b64(salt),"nonce":_b64(nonce),"wrapped_key":_b64(wrapped)})
    header={"schema":"aetherstack.decision-review-recovery-encrypted-package/1","algorithm":"X25519-HKDF-SHA256+A256GCM","recipients":recipient_entries}
    aad=json.dumps(header,sort_keys=True,separators=(",",":")).encode()
    nonce=secrets.token_bytes(12); ciphertext=AESGCM(dek).encrypt(nonce,_package_bytes(root),DOMAIN+aad)
    envelope={**header,"payload_nonce":_b64(nonce),"ciphertext":_b64(ciphertext)}
    raw=json.dumps(envelope,sort_keys=True,separators=(",",":")).encode()
    if output.exists(): raise ValueError("encrypted_output_exists")
    output.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f: f.write(raw); f.flush(); os.fsync(f.fileno())
    return {"encrypted":True,"recipient_key_ids":sorted(ids),"ciphertext_sha256":hashlib.sha256(raw).hexdigest(),"authorization_changed":False}

def decrypt_package(encrypted:Path, private_path:Path, output_dir:Path)->dict:
    raw=encrypted.read_bytes()
    if len(raw)>MAX_PACKAGE_BYTES*2: raise ValueError("encrypted_recovery_package_too_large")
    envelope=json.loads(raw); kid=_key_id(_load_private(private_path).public_key())
    if envelope.get("schema")!="aetherstack.decision-review-recovery-encrypted-package/1": raise ValueError("encrypted_package_schema_invalid")
    entry=next((item for item in envelope.get("recipients",[]) if item.get("key_id")==kid),None)
    if entry is None: raise ValueError("recipient_key_not_authorized")
    private=_load_private(private_path)
    eph=X25519PublicKey.from_public_bytes(_unb64(entry["ephemeral_public_key"]))
    shared=private.exchange(eph); salt=_unb64(entry["salt"])
    kek=HKDF(algorithm=hashes.SHA256(),length=32,salt=salt,info=DOMAIN+b"wrap\0"+kid.encode()).derive(shared)
    dek=AESGCM(kek).decrypt(_unb64(entry["nonce"]),_unb64(entry["wrapped_key"]),DOMAIN+b"recipient\0"+kid.encode())
    header={k:envelope[k] for k in ("schema","algorithm","recipients")}
    aad=json.dumps(header,sort_keys=True,separators=(",",":")).encode()
    plaintext=AESGCM(dek).decrypt(_unb64(envelope["payload_nonce"]),_unb64(envelope["ciphertext"]),DOMAIN+aad)
    if len(plaintext)>MAX_PACKAGE_BYTES: raise ValueError("recovery_package_too_large")
    if output_dir.exists(): raise ValueError("decryption_output_exists")
    output_dir.mkdir(parents=True,mode=0o700)
    try:
        with zipfile.ZipFile(io.BytesIO(plaintext)) as archive:
            entries=archive.infolist(); total=0; names=set()
            for item in entries:
                _validate_relative(item.filename)
                mode=(item.external_attr>>16)&0o170000
                if mode not in (0,stat.S_IFREG) or item.filename in names: raise ValueError("recovery_archive_entry_invalid")
                names.add(item.filename); total+=item.file_size
                if total>MAX_PACKAGE_BYTES: raise ValueError("recovery_package_too_large")
            for item in entries:
                target=output_dir.joinpath(*PurePosixPath(item.filename).parts)
                target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"wb") as handle: handle.write(archive.read(item))
    except Exception:
        import shutil; shutil.rmtree(output_dir,ignore_errors=True); raise
    manifests=list(output_dir.rglob("recovery-package.json"))
    return {"decrypted":True,"recipient_key_id":kid,"output_directory":str(output_dir),"manifest_paths":[str(p) for p in manifests],"authorization_changed":False}
