"""FastSandbox: a declarative framework for tasks and agents that run in throw-away sandboxes.

The part of fastsandbox that is Python alone: an application declares tasks with decorators, and
each run of a task gets a sandbox of its own, launched from the sandbox spec its task and its
inputs describe (its kit, network rules, mounts and keys), kept running while the task runs, and
removed afterwards, on an error or a cancellation too, unless the task keeps it. The function of
a task runs on the host; only what it asks its sandbox to run is isolated. The signature of a task
drives the rest: its inputs and result are validated by Pydantic, its context and dependencies are
injected, and markers mount or upload host directories.
"""

from .agents import AgentRun as AgentRun
from .agents import AgentRunner as AgentRunner
from .applications import FastSandbox as FastSandbox
from .applications import run as run
from .context import Context as Context
from .network import Network as Network
from .params import Depends as Depends
from .params import Mounted as Mounted
from .params import Uploaded as Uploaded
from .params import WorkspaceDir as WorkspaceDir
from .tasks import Task as Task
