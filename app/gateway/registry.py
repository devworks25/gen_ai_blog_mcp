"""The list of MCP servers behind the gateway, and who may use them."""

from app.servers.assistant.server import server as assistant_server
from app.servers.comments.server import server as comments_server
from app.servers.posts.server import server as posts_server
from app.servers.writing.server import server as writing_server

# Tool names must be unique across all servers.
PUBLIC_SERVERS = [posts_server, comments_server]
SIGNED_IN_SERVERS = [writing_server, assistant_server]
