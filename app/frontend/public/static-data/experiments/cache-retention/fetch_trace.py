"""Fetch the first 1,000 released records per partition without unpacking the archive.

Usage: python fetch_trace.py CACHE_DIR
Source: Liu et al., Agentic Coding in the Wild (2026), AzurePublicDataset, CC BY 4.0.
"""
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
from urllib.request import Request, urlopen

BASE = "https://github.com/Azure/AzurePublicDataset/releases/download/ghcp-coding-agent-2026"


def fetch(day, directory):
    url = f"{BASE}/date.{day}.tar.gz"
    target = directory / f"{day}.jsonl"
    temp = target.with_suffix(".partial")
    count = 0
    members = []
    with urlopen(Request(url, headers={"User-Agent": "AetherStack-research"}), timeout=120) as response, tarfile.open(fileobj=response, mode="r|gz") as archive, temp.open("wb") as out:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".jsonl.gz"):
                continue
            members.append(member.name)
            # Gzip requires seek/tell support from its input. Buffer one compressed shard.
            with gzip.GzipFile(fileobj=io.BytesIO(archive.extractfile(member).read())) as records:
                for line in records:
                    if line.strip():
                        out.write(line)
                        count += 1
                    if count == 1000:
                        break
            if count == 1000:
                break
    if count != 1000:
        raise ValueError(f"Expected 1000 records, got {count}")
    temp.replace(target)
    return dict(day=day,url=url,shards=members,records=count,
                sample_sha256=hashlib.file_digest(target.open("rb"),"sha256").hexdigest())


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda d: fetch(d, directory), ["2026-06-01","2026-06-07"]))
    (directory/"manifest.json").write_text(json.dumps(result,indent=2))
    print(result)
