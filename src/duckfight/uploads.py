"""Validate and atomically publish local ONNX uploads without replacing existing files."""

import asyncio
import hashlib
import os
import re
import secrets
from pathlib import Path

from fastapi import HTTPException, Request

from .policy import OnnxPolicy

MAX_UPLOAD_BYTES = 32 * 1024 * 1024


async def upload_policy(request: Request, directory: Path) -> dict:
    filename = request.query_params.get("filename", "")
    if (
        not filename
        or len(filename) > 200
        or "/" in filename
        or "\\" in filename
        or Path(filename).suffix.lower() != ".onnx"
    ):
        raise HTTPException(400, "Choose a single .onnx policy file")
    length = request.headers.get("content-length")
    if length:
        try:
            declared = int(length)
        except ValueError as error:
            raise HTTPException(400, "Invalid upload length") from error
        if declared > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Policy files must be 32 MiB or smaller")
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".upload-{secrets.token_hex(12)}.part"
    digest, size = hashlib.sha256(), 0
    try:
        with temporary.open("xb") as target:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Policy files must be 32 MiB or smaller")
                digest.update(chunk)
                target.write(chunk)
        if not size:
            raise HTTPException(400, "The selected file is empty")
        try:
            policy = await asyncio.to_thread(OnnxPolicy, temporary)
        except Exception as error:
            raise HTTPException(400, f"Policy rejected: {error}") from error
        fingerprint = digest.hexdigest()
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(filename).stem).strip("-")[:64] or "policy"
        for name in (f"{stem}.onnx", f"{stem}-{fingerprint[:12]}.onnx"):
            destination = directory / name
            try:
                # A hard link atomically publishes the validated bytes, with no overwrites.
                os.link(temporary, destination)
                break
            except FileExistsError:
                if (
                    destination.is_file()
                    and not destination.is_symlink()
                    and hashlib.sha256(destination.read_bytes()).hexdigest() == fingerprint
                ):
                    break  # The same file is already available.
        else:
            raise HTTPException(409, "Policy filename conflict. Rename the file and upload again.")
        return {
            "id": destination.name,
            "name": destination.stem,
            "sha256": fingerprint,
            "contract": policy.identity["contract"],
            "declared_tactic": policy.identity["declared_tactic"],
            "size": size,
        }
    finally:
        temporary.unlink(missing_ok=True)
