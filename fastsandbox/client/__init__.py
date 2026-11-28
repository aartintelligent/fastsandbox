"""The client of the daemon: `docker-sandbox`, the typed client of the `sandboxd` socket.

`await connect()` opens a `Client`: it reaches the socket of the current user, checks the health
of the daemon and its API version, and gives every other handle, one module per domain of the
crate: the sandboxes and their sessions, the daemon, its images, its events, its network policy,
its MCP gateway and its approval prompts, and the API keys its proxy writes for a sandbox.
"""

from .client import Client as Client
from .client import Creation as Creation
from .client import connect as connect
from .daemon import Daemon as Daemon
from .events import Events as Events
from .images import Images as Images
from .keys import ProxiedKey as ProxiedKey
from .mcp import Mcp as Mcp
from .policy import Policy as Policy
from .prompts import Prompts as Prompts
from .sandbox import Sandbox as Sandbox
from .sandboxes import Sandboxes as Sandboxes
from .sessions import Interactive as Interactive
from .sessions import Session as Session
from .ssh import SshTunnel as SshTunnel
from .streams import Stream as Stream
