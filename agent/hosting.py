"""Загрузка медиа в S3-совместимое хранилище: Instagram забирает файлы по публичной ссылке."""
from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path

from .config import env


def upload(path: Path) -> str:
    import boto3

    bucket = env("S3_BUCKET", required=True)
    base = env("S3_PUBLIC_BASE_URL", required=True).rstrip("/")
    s3 = boto3.client(
        "s3",
        endpoint_url=env("S3_ENDPOINT_URL") or None,
        aws_access_key_id=env("S3_ACCESS_KEY_ID", required=True),
        aws_secret_access_key=env("S3_SECRET_ACCESS_KEY", required=True),
        region_name=env("S3_REGION", "auto"),
    )
    key = f"insta-agent/{uuid.uuid4().hex[:10]}-{path.name}"
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    s3.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": ctype})
    return f"{base}/{key}"
