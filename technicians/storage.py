"""Private Supabase Storage adapter for ToolUp verification documents (zero extra dependencies)."""

import json
import mimetypes
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid

from django.conf import settings

SUPABASE_URI_PREFIX = "supabase://"
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class SupabaseStorageError(RuntimeError):
    """Raised when uploading to or signing from Supabase Storage fails."""


def _is_placeholder(value: str) -> bool:
    lowered = value.strip().lower()
    return (
        not lowered
        or "replace-with-" in lowered
        or "<project-ref>" in lowered
        or "your-" in lowered
    )


def is_supabase_storage_configured() -> bool:
    """Return True only when real SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are configured."""
    url = getattr(settings, "SUPABASE_URL", "")
    key = getattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
    return (
        bool(url)
        and url.startswith("https://")
        and not _is_placeholder(url)
        and not _is_placeholder(key)
    )


def is_supabase_path(path_name: str | None) -> bool:
    """Return True if a VerificationDocument file_path points to Supabase Storage."""
    return bool(path_name and str(path_name).startswith(SUPABASE_URI_PREFIX))


def parse_supabase_path(path_name: str) -> tuple[str, str]:
    """Split 'supabase://<bucket>/<object_path>' into (bucket, object_path)."""
    remainder = str(path_name)[len(SUPABASE_URI_PREFIX) :]
    bucket, _, object_path = remainder.partition("/")
    if not bucket or not object_path:
        raise SupabaseStorageError("Invalid Supabase Storage URI format.")
    return bucket, object_path


def _sanitize_filename(name: str) -> str:
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or "credential"


def upload_verification_document(uploaded_file, owner_prefix: str, doc_type: str) -> str:
    """Upload a verification file to the private Supabase Storage bucket and return its URI."""
    if not is_supabase_storage_configured():
        raise SupabaseStorageError("Supabase Storage is not configured.")

    bucket = getattr(settings, "SUPABASE_STORAGE_BUCKET", "verification-documents")
    safe_name = _sanitize_filename(getattr(uploaded_file, "name", "credential"))
    object_path = f"{owner_prefix}/{doc_type.lower()}/{uuid.uuid4().hex[:10]}_{safe_name}"
    quoted_path = urllib.parse.quote(object_path, safe="/")

    endpoint = f"{settings.SUPABASE_URL}/storage/v1/object/{bucket}/{quoted_path}"
    content_type = (
        getattr(uploaded_file, "content_type", None)
        or mimetypes.guess_type(safe_name)[0]
        or "application/octet-stream"
    )
    payload = uploaded_file.read()
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)

    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Content-Type": content_type,
            "x-upsert": "true",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status not in {200, 201}:
                raise SupabaseStorageError(f"Supabase upload failed with HTTP {resp.status}.")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:200]
        raise SupabaseStorageError(f"Supabase upload error ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise SupabaseStorageError(f"Could not reach Supabase Storage: {exc.reason}") from exc

    return f"{SUPABASE_URI_PREFIX}{bucket}/{object_path}"


def create_signed_download_url(stored_path: str, expires_in: int | None = None) -> str | None:
    """Request a short-lived signed URL for a private Supabase Storage object."""
    if not is_supabase_storage_configured() or not is_supabase_path(stored_path):
        return None

    bucket, object_path = parse_supabase_path(stored_path)
    quoted_path = urllib.parse.quote(object_path, safe="/")
    ttl = expires_in or getattr(settings, "SUPABASE_SIGNED_URL_EXPIRES_SECONDS", 120)
    endpoint = f"{settings.SUPABASE_URL}/storage/v1/object/sign/{bucket}/{quoted_path}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps({"expiresIn": int(ttl)}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, ValueError):
        return None

    signed_rel = data.get("signedURL") or data.get("signedUrl") or ""
    if not signed_rel:
        return None
    if signed_rel.startswith(("http://", "https://")):
        return signed_rel
    if not signed_rel.startswith("/"):
        signed_rel = "/" + signed_rel
    if not signed_rel.startswith("/storage/v1"):
        signed_rel = "/storage/v1" + signed_rel
    return f"{settings.SUPABASE_URL}{signed_rel}"
