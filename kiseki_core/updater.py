"""GitHub Releases dual-track update checker for kiseki-lang (kiseki-v*)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

GITHUB_REPO = "RedRea1ity/alison-vs-kiseki"
TRACK_PREFIX = "kiseki-v"
CURRENT_VERSION = "1.2.1"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"


@dataclass
class UpdateInfo:
    ok: bool
    has_update: bool = False
    current_version: str = CURRENT_VERSION
    latest_version: str = CURRENT_VERSION
    latest_tag: str = f"{TRACK_PREFIX}{CURRENT_VERSION}"
    download_url: str = RELEASES_PAGE
    html_url: str = RELEASES_PAGE
    notes: str = ""
    error: str | None = None


def _parse_version_tuple(version: str) -> tuple[int, ...]:
    cleaned = (version or "").strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:]
    if "-" in cleaned:
        cleaned = cleaned.split("-", 1)[0]
    parts: list[int] = []
    for seg in cleaned.split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def strip_track_prefix(tag: str, prefix: str = TRACK_PREFIX) -> str:
    s = (tag or "").strip()
    if prefix and s.startswith(prefix):
        s = s[len(prefix) :]
    elif s.lower().startswith("v"):
        s = s[1:]
    if "-" in s:
        s = s.split("-", 1)[0]
    return s.strip() or "0.0.0"


def compare_versions(remote_ver: str, current_ver: str) -> int:
    r = _parse_version_tuple(remote_ver)
    c = _parse_version_tuple(current_ver)
    if r > c:
        return 1
    if r < c:
        return -1
    return 0


def check_for_updates(
    *,
    repo: str = GITHUB_REPO,
    track_prefix: str = TRACK_PREFIX,
    current_version: str = CURRENT_VERSION,
    asset_suffix: str = ".exe",
    timeout: float = 10.0,
) -> UpdateInfo:
    """Query GitHub Releases API for the latest release matching `track_prefix`."""
    releases_page = f"https://github.com/{repo}/releases"
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases?per_page=20",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"KisekiLang-PC/{current_version}",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            releases = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
        return UpdateInfo(
            ok=False,
            current_version=current_version,
            html_url=releases_page,
            download_url=releases_page,
            error=str(exc),
        )

    if not isinstance(releases, list):
        return UpdateInfo(
            ok=False,
            current_version=current_version,
            html_url=releases_page,
            download_url=releases_page,
            error="GitHub 响应格式异常",
        )

    matched = None
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "")
        if tag.startswith(track_prefix):
            matched = rel
            break

    if matched is None:
        return UpdateInfo(
            ok=True,
            has_update=False,
            current_version=current_version,
            latest_version=current_version,
            latest_tag=f"{track_prefix}{current_version}",
            html_url=releases_page,
            download_url=releases_page,
        )

    tag = str(matched.get("tag_name") or "")
    remote_ver = strip_track_prefix(tag, track_prefix)
    html_url = str(matched.get("html_url") or releases_page)
    notes = str(matched.get("body") or "").strip()[:160]
    download_url = html_url
    for asset in matched.get("assets") or []:
        if isinstance(asset, dict) and str(asset.get("name") or "").endswith(asset_suffix):
            download_url = str(asset.get("browser_download_url") or html_url)
            break

    return UpdateInfo(
        ok=True,
        has_update=compare_versions(remote_ver, current_version) > 0,
        current_version=current_version,
        latest_version=remote_ver,
        latest_tag=tag,
        download_url=download_url,
        html_url=html_url,
        notes=notes,
    )
