"""File-based config layer (Agent Workspace plan, 2026-05-05).

Source of truth for agents, skills, custom instructions, and MCP server
definitions is the filesystem under ``~/.nirvana/``. The DB only stores
conversations referencing slugs.
"""

from app.lib.files.base import (
    NIRVANA_ROOT,
    FileKind,
    FrontmatterError,
    SlugError,
    dir_fingerprint,
    slug_path,
    invalidate_caches,
    register_cache_invalidator,
)

__all__ = [
    "NIRVANA_ROOT",
    "FileKind",
    "FrontmatterError",
    "SlugError",
    "dir_fingerprint",
    "slug_path",
    "invalidate_caches",
    "register_cache_invalidator",
]
