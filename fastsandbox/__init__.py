"""fastsandbox: Docker Sandboxes for Python.

A typed async client of the `sandboxd` socket of Docker Sandboxes (`sbx`),
built on the Rust library `docker-sandbox`, and FastSandbox, a declarative
framework for tasks and AI agents that run in throw-away sandboxes.
"""

from . import _native
from ._native import __version__ as __version__
from ._native import default_socket_path as default_socket_path
from .blueprint import Keys as Keys
from .blueprint import KeySpec as KeySpec
from .blueprint import Launch as Launch
from .blueprint import Lease as Lease
from .blueprint import SandboxSpec as SandboxSpec
from .client import Client as Client
from .client import Creation as Creation
from .client import Daemon as Daemon
from .client import Events as Events
from .client import Images as Images
from .client import Interactive as Interactive
from .client import Mcp as Mcp
from .client import Policy as Policy
from .client import Prompts as Prompts
from .client import ProxiedKey as ProxiedKey
from .client import Sandbox as Sandbox
from .client import Sandboxes as Sandboxes
from .client import Session as Session
from .client import SshTunnel as SshTunnel
from .client import Stream as Stream
from .client import connect as connect
from .exceptions import ApiError as ApiError
from .exceptions import CommandFailedError as CommandFailedError
from .exceptions import ConflictError as ConflictError
from .exceptions import DaemonUnavailableError as DaemonUnavailableError
from .exceptions import InvalidHostPatternError as InvalidHostPatternError
from .exceptions import InvalidSpecError as InvalidSpecError
from .exceptions import LaunchError as LaunchError
from .exceptions import NotFoundError as NotFoundError
from .exceptions import SandboxError as SandboxError
from .exceptions import SandboxTimeoutError as SandboxTimeoutError
from .exceptions import TaskError as TaskError
from .framework import AgentRun as AgentRun
from .framework import AgentRunner as AgentRunner
from .framework import Context as Context
from .framework import Depends as Depends
from .framework import FastSandbox as FastSandbox
from .framework import Mounted as Mounted
from .framework import Network as Network
from .framework import Task as Task
from .framework import Uploaded as Uploaded
from .framework import WorkspaceDir as WorkspaceDir
from .framework import run as run
from .kits import Agent as Agent
from .kits import AgentKey as AgentKey
from .kits import Headless as Headless
from .kits import Kit as Kit
from .kits import KitAgent as KitAgent
from .kits import KitCache as KitCache
from .kits import KitCompiler as KitCompiler
from .kits import KitDescriptor as KitDescriptor
from .kits import KitForge as KitForge
from .kits import KitPackage as KitPackage
from .kits import KitRef as KitRef
from .kits import LifecycleStep as LifecycleStep
from .kits import McpServer as McpServer
from .kits import Mixin as Mixin
from .models import CreateRequest as CreateRequest
from .models import CredentialsUpdate as CredentialsUpdate
from .models import CustomSecret as CustomSecret
from .models import ExecOutput as ExecOutput
from .models import ExecSpec as ExecSpec
from .models import McpServerCheck as McpServerCheck
from .models import NetworkCheck as NetworkCheck
from .models import PortBinding as PortBinding
from .models import RuleChange as RuleChange
from .models import Workspace as Workspace
from .utils import unique_name as unique_name

SOCKET_ENV: str = _native.SOCKET_ENV
"""The environment variable that names the socket of the daemon, `DOCKER_SANDBOXES_API`.

`connect` and `default_socket_path` read it first, before the state directory of `sbx`.
"""

SUPPORTED_API: tuple[str, str] = _native.SUPPORTED_API
"""The API versions of the daemon this release supports: the minimum, included, and the maximum,
excluded.

`("0.52.0", "0.53.0")` is `>=0.52.0, <0.53.0`: `connect` refuses a daemon outside it, unless its
`version_policy` says otherwise.
"""
