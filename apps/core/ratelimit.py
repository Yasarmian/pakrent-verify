"""Small cache-backed fixed-window rate limiter used by web views (DRF views use DRF throttles)."""
import hashlib

from django.core.cache import cache


def client_ip(request) -> str:
    # Behind Render/Railway the platform proxy sets X-Forwarded-For; use the first hop only.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")) or "unknown"


def truncated_ip(request) -> str:
    """Minimal security metadata: drop the last IPv4 octet / keep IPv6 /48."""
    ip = client_ip(request)
    if "." in ip:
        parts = ip.split(".")
        return ".".join(parts[:3] + ["0"]) if len(parts) == 4 else ""
    if ":" in ip:
        return ":".join(ip.split(":")[:3]) + "::"
    return ""


def hit(bucket: str, identity: str, limit: int, window_seconds: int) -> bool:
    """Record a hit; return True when the caller is still within the limit."""
    key = "rl:" + hashlib.sha256(f"{bucket}:{identity}".encode()).hexdigest()
    added = cache.add(key, 1, window_seconds)
    if added:
        return True
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, window_seconds)
        count = 1
    return count <= limit


def reset(bucket: str, identity: str):
    cache.delete("rl:" + hashlib.sha256(f"{bucket}:{identity}".encode()).hexdigest())
