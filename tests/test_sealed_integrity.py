"""Recompute sha256 of data/test_sealed/* and compare to data/sealed_manifest.json."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def test_sealed_manifest_integrity():
    manifest_path = Path("data/sealed_manifest.json")
    assert manifest_path.exists(), "data/sealed_manifest.json is missing"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", {})
    assert files, "sealed_manifest.json has no file hashes"
    assert manifest.get("test_count", 0) >= 30, "sealed test set must have >= 30 claims"

    for rel_path, expected_hash in files.items():
        p = Path(rel_path)
        assert p.exists(), f"Missing sealed file: {rel_path}"
        actual_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        assert actual_hash == expected_hash, f"Sealed file modified: {rel_path}"
