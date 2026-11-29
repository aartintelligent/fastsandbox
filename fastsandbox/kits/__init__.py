"""Kits: the packages sandboxes are created from, their composition, and the mixins of Python.

The kit domain of `docker-sandbox` (a kit package and the agent it describes) and
`docker-sandbox-kit`: the forge, which writes a package without the `sbx` CLI, the compiler,
which captures it from the CLI, the cache that keeps packages for the next sandboxes, the
descriptors of the mixins written in Python, the MCP servers of an agent, and the agents `sbx`
knows with their profiles.
"""

from .agents import Agent as Agent
from .agents import AgentKey as AgentKey
from .agents import Headless as Headless
from .cache import KitCache as KitCache
from .cache import default_cache_dir as default_cache_dir
from .compiler import KitCompiler as KitCompiler
from .descriptor import GATEWAY_ENV as GATEWAY_ENV
from .descriptor import LIFECYCLE as LIFECYCLE
from .descriptor import NETWORK as NETWORK
from .descriptor import Capability as Capability
from .descriptor import KitDescriptor as KitDescriptor
from .descriptor import LifecycleCapability as LifecycleCapability
from .descriptor import LifecycleConfig as LifecycleConfig
from .descriptor import LifecycleStep as LifecycleStep
from .descriptor import NetworkCapability as NetworkCapability
from .descriptor import NetworkConfig as NetworkConfig
from .descriptor import NetworkRules as NetworkRules
from .forge import KitForge as KitForge
from .kit import Kit as Kit
from .kit import KitRef as KitRef
from .mcp import McpServer as McpServer
from .mixins import Mixin as Mixin
from .package import KitAgent as KitAgent
from .package import KitPackage as KitPackage
