"""`docker-sandbox-blueprint`: a whole sandbox described as data, checked, and launched.

A `SandboxSpec` describes everything a sandbox receives but its name and the values of its keys,
`KeySpec` where each key goes and `Keys` its value at launch. `SandboxSpec.launch()` applies it, as
the crate does, and returns the `Lease` that owns the sandbox until it is shut down, with the
`Report` of what the launch did (`fastsandbox.models`).
"""

from .keys import Keys as Keys
from .keys import KeySpec as KeySpec
from .lease import Launch as Launch
from .lease import Lease as Lease
from .spec import SandboxSpec as SandboxSpec
