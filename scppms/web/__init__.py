"""Web view for SCPPMS: JSON API + single-page UI over the same controllers as the CLI."""
from .api import InboxNotifier, Reply, WebApi
from .server import build_api, serve

__all__ = ["InboxNotifier", "Reply", "WebApi", "build_api", "serve"]
