"""A fake `sandboxd` on a Unix socket, its requests and its answers.

`FakeDaemon` speaks enough of the daemon API for the client and FastSandbox: health, the life
cycle of sandboxes, held sessions, command execution, attached executions and agent sessions,
network rules, credentials, files, image loading, and the pulls and exports of its published kits
with the kit settings. Its state is in memory and every request is recorded.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import re
import shutil
import tarfile
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Self
from urllib.parse import parse_qs, unquote, urlsplit

from ..models import ExecOutput
from .kits import PublishedKit, published_kits, repository

__all__ = ["FakeDaemon", "Request", "Response"]

_REASONS = {
    101: "Switching Protocols",
    200: "OK",
    201: "Created",
    400: "Bad Request",
    404: "Not Found",
    409: "Conflict",
    500: "Internal Server Error",
    501: "Not Implemented",
}


@dataclass
class Request:
    """A request the fake daemon received.

    Attributes:
        method: HTTP method.
        path: Path, without the query string.
        query: Query parameters, the last value of each.
        headers: Headers, lowercase names.
        body: Raw body.
        params: Parameters of the matched route, e.g. `{"name": "job-42"}`.
    """

    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: bytes
    params: dict[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        """The body, decoded as JSON (`None` when empty)."""
        return json.loads(self.body) if self.body else None


@dataclass
class Response:
    """An answer of the fake daemon.

    Attributes:
        status: HTTP status.
        body: A JSON value, sent as JSON.
        lines: JSON values sent as an NDJSON stream instead of `body`.
        hold: Keeps the (empty) streamed body open until the client leaves,
            as the daemon does for a session.
        raw: Bytes sent as they are instead of `body`, e.g. a tar archive.
        content_type: The content type of `raw`.
    """

    status: int = 200
    body: Any = None
    lines: list[Any] | None = None
    hold: bool = False
    raw: bytes | None = None
    content_type: str = "application/octet-stream"


Handler = Callable[[Request], Response | Awaitable[Response]]
"""Answers a request of a route."""


ExecHandler = Callable[[str, list[str]], ExecOutput | Awaitable[ExecOutput]]
"""Decides what a command prints and exits with, from the sandbox name and the command: one of
`POST /sandbox/{name}/exec`, one attached (`exec/attach`), or the agent of an agent session."""


@dataclass
class _Attached(Response):
    """The answer of an attached execution: `101 Switching Protocols`, then its output.

    Attributes:
        exec_id: The identifier of the execution, in the `Sandboxes-Exec-Id` header.
        tty: Whether the output is raw, as with a terminal, rather than multiplexed.
        run: Runs the command once the connection is switched, and gives its output.
    """

    exec_id: str = ""
    tty: bool = False
    run: Callable[[], Awaitable[ExecOutput]] | None = None


def _message(status: int, message: str, code: str | None = None) -> Response:
    """An error answer in the shape of the daemon, with its `code` when it gives one."""
    body = {"message": message} if code is None else {"message": message, "code": code}
    return Response(status, body)


class FakeDaemon:
    """A fake `sandboxd` on a Unix socket, for tests.

    Attributes:
        version: The `sbx` version it reports.
        api_version: The API version it reports.
        sandboxes: The sandboxes, by name, in the shape of `GET /sandbox/{name}`.
        rules: The network rules added through it: those of a client, and the HTTP rules of
            a launch. The host rules of a launch are a mixin of its kit, in the creation
            request.
        files: The files of the sandboxes, by `(sandbox, absolute path)`: what
            `PUT /sandbox/{name}/files` extracted, and what `GET` archives.
        kits: The published kits it pulls and exports, by repository, e.g.
            `docker.io/sbx/shell`: `shell` and `claude` at first.
        settings: The daemon settings it knows, by key; an unknown one is a `404`, as the
            daemon answers. The kit settings allow local, unsigned kits at first.
        requests: Every request received, in order.
    """

    def __init__(self, *, version: str = "v0.54.1", api_version: str = "0.52.0") -> None:
        self.version = version
        self.api_version = api_version
        self.sandboxes: dict[str, dict[str, Any]] = {}
        self.rules: list[dict[str, Any]] = []
        self.files: dict[tuple[str, str], bytes] = {}
        self.kits: dict[str, PublishedKit] = published_kits()
        self.settings: dict[str, Any] = {"kit.allowLocalKits": True, "kit.requireSignature": False}
        self.requests: list[Request] = []
        self._routes: list[tuple[str, re.Pattern[str], Handler]] = []
        self._exec: ExecHandler = lambda sandbox, cmd: ExecOutput(exit_code=0)
        self._dir: Path | None = None
        self._server: asyncio.Server | None = None
        self._holds: dict[str, list[asyncio.Event]] = {}
        self._executions: dict[str, dict[str, Any]] = {}
        self._default_routes()

    # Set-up.

    @property
    def socket_path(self) -> Path:
        """The socket to connect to (`fastsandbox.connect(daemon.socket_path)`)."""
        if self._dir is None:
            raise RuntimeError("the fake daemon is not started")
        return self._dir / "sandboxd.sock"

    async def start(self) -> None:
        """Starts listening."""
        self._dir = Path(tempfile.mkdtemp(prefix="fastsandbox-fake-"))
        self._server = await asyncio.start_unix_server(self._serve, path=str(self.socket_path))

    async def stop(self) -> None:
        """Stops listening and closes held sessions."""
        for events in self._holds.values():
            for event in events:
                event.set()
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._server.wait_closed(), 1)
        if self._dir is not None:
            shutil.rmtree(self._dir, ignore_errors=True)
        self._server = None

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()

    def route(self, method: str, pattern: str) -> Callable[[Handler], Handler]:
        """Registers a handler for `method` on `pattern`, e.g. `/sandbox/{name}/ports`.

        It comes ahead of the built-in routes.
        """

        def register(handler: Handler) -> Handler:
            self._routes.insert(0, (method.upper(), _compile(pattern), handler))
            return handler

        return register

    def on_exec(self, handler: ExecHandler) -> ExecHandler:
        """Decides what commands print and exit with; usable as a decorator.

        It answers the commands run with `exec`, those attached (`Sandbox.attach`, which an
        agent task runs its agent with), and agent sessions, given `[agent, *args]`: the agent
        of the sandbox and the arguments of the session.
        """
        self._exec = handler
        return handler

    def requests_to(self, method: str, pattern: str) -> list[Request]:
        """The recorded requests matching `method` and `pattern`."""
        regex = _compile(pattern)
        return [r for r in self.requests if r.method == method.upper() and regex.fullmatch(r.path)]

    # Serving.

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Serves the requests of one connection."""
        try:
            while True:
                request = await _read_request(reader)
                if request is None:
                    break
                self.requests.append(request)
                response = await self._dispatch(request)
                if isinstance(response, _Attached):
                    await self._attached(reader, writer, request, response)
                    break
                await self._send(writer, request, response)
                if response.hold:
                    break
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _dispatch(self, request: Request) -> Response:
        """Finds the handler of a request and calls it."""
        for method, regex, handler in self._routes:
            if method == request.method and (match := regex.fullmatch(request.path)):
                request.params = {k: unquote(v) for k, v in match.groupdict().items()}
                outcome = handler(request)
                return await outcome if asyncio.iscoroutine(outcome) else outcome  # type: ignore[return-value]
        return _message(404, f"no route for {request.method} {request.path}")

    async def _send(
        self, writer: asyncio.StreamWriter, request: Request, response: Response
    ) -> None:
        """Writes a response, streamed when it has lines or holds."""
        reason = _REASONS.get(response.status, "Status")
        head = f"HTTP/1.1 {response.status} {reason}\r\n"
        if response.raw is not None:
            head += f"content-type: {response.content_type}\r\n"
            head += f"content-length: {len(response.raw)}\r\n\r\n"
            writer.write(head.encode() + response.raw)
            await writer.drain()
            return
        if response.lines is None and not response.hold:
            body = json.dumps(response.body if response.body is not None else {}).encode()
            head += f"content-type: application/json\r\ncontent-length: {len(body)}\r\n\r\n"
            writer.write(head.encode() + body)
            await writer.drain()
            return
        head += "content-type: application/x-ndjson\r\ntransfer-encoding: chunked\r\n\r\n"
        writer.write(head.encode())
        for line in response.lines or []:
            data = json.dumps(line).encode() + b"\n"
            writer.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
        await writer.drain()
        if response.hold:
            event = asyncio.Event()
            name = request.params.get("name", "")
            self._holds.setdefault(name, []).append(event)
            closed = asyncio.ensure_future(writer.wait_closed())
            waited = asyncio.ensure_future(event.wait())
            await asyncio.wait({closed, waited}, return_when=asyncio.FIRST_COMPLETED)
            for pending in (closed, waited):
                pending.cancel()
            with contextlib.suppress(ValueError):
                self._holds[name].remove(event)
        writer.write(b"0\r\n\r\n")
        with contextlib.suppress(ConnectionError):
            await writer.drain()

    async def _attached(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        request: Request,
        response: _Attached,
    ) -> None:
        """Switches the connection to a raw stream, then runs the command and sends its output.

        Without a terminal, the output is multiplexed as the daemon does (the 8-byte header of
        Docker, stream 1 for stdout and 2 for stderr); with one, it is raw. What the client
        writes, the standard input, is read and left aside. The end of the output is the end of
        the stream the client reads; the connection closes once the client leaves, or the fake
        stops.
        """
        head = (
            "HTTP/1.1 101 Switching Protocols\r\nconnection: Upgrade\r\nupgrade: tcp\r\n"
            f"sandboxes-exec-id: {response.exec_id}\r\n\r\n"
        )
        writer.write(head.encode())
        await writer.drain()
        # Reading the standard input keeps the connection from being reset when it closes.
        stdin = asyncio.ensure_future(reader.read())
        execution = self._executions[response.exec_id]
        try:
            output = await response.run() if response.run is not None else ExecOutput(exit_code=0)
            stdout, stderr = output.stdout.encode(), output.stderr.encode()
            if response.tty:
                writer.write(stdout + stderr)
            else:
                for stream, data in ((1, stdout), (2, stderr)):
                    if data:
                        writer.write(bytes([stream, 0, 0, 0]) + len(data).to_bytes(4, "big") + data)
            execution.update(running=False, exit_code=output.exit_code)
            writer.write_eof()
            await writer.drain()
            event = asyncio.Event()
            name = request.params.get("name", "")
            self._holds.setdefault(name, []).append(event)
            waited = asyncio.ensure_future(event.wait())
            await asyncio.wait({stdin, waited}, return_when=asyncio.FIRST_COMPLETED)
            waited.cancel()
            with contextlib.suppress(ValueError):
                self._holds[name].remove(event)
        finally:
            execution["running"] = False
            stdin.cancel()

    def _release(self, name: str) -> None:
        """Closes the held sessions of the sandbox `name`."""
        for event in self._holds.pop(name, []):
            event.set()

    # Built-in routes.

    def _default_routes(self) -> None:
        """The routes of the fake daemon."""
        routes: list[tuple[str, str, Handler]] = [
            ("GET", "/daemon/health", self._health),
            ("GET", "/sandbox", lambda r: Response(200, list(self.sandboxes.values()))),
            ("POST", "/sandbox", self._create),
            ("GET", "/sandbox/{name}", self._inspect),
            ("DELETE", "/sandbox/{name}", self._delete),
            ("POST", "/sandbox/{name}/start", lambda r: self._set_status(r, "running")),
            ("POST", "/sandbox/{name}/stop", lambda r: self._set_status(r, "stopped")),
            ("GET", "/sandbox/{name}/session", self._session),
            ("POST", "/sandbox/{name}/exec", self._exec_route),
            ("POST", "/sandbox/{name}/exec/attach", self._attach),
            ("POST", "/sandbox/{name}/agent/session", self._agent_session),
            ("GET", "/sandbox/{name}/exec/{exec_id}", self._exec_inspect),
            ("POST", "/sandbox/{name}/exec/{exec_id}/resize", self._resize),
            ("POST", "/sandbox/{name}/ssh", lambda r: _message(501, "not faked")),
            ("PUT", "/sandbox/{name}/files", self._put_files),
            ("GET", "/sandbox/{name}/files", self._get_files),
            ("POST", "/sandbox/{name}/credentials", self._credentials),
            ("GET", "/sandbox/{name}/ports", lambda r: self._known(r, lambda s: s["ports"])),
            ("GET", "/policy/network/rules", self._rules),
            ("POST", "/policy/network/rules", self._apply_rules),
            ("POST", "/docker/images/load", lambda r: Response(200, {"message": "image loaded"})),
            ("GET", "/docker/images", lambda r: Response(200, [])),
            ("POST", "/docker/images/create", self._pull),
            ("GET", "/docker/images/export", self._export),
            ("GET", "/daemon/settings/{key}", self._setting),
        ]
        for method, pattern, handler in routes:
            self._routes.append((method, _compile(pattern), handler))

    def _health(self, request: Request) -> Response:
        """`GET /daemon/health`."""
        return Response(
            200,
            {
                "status": "healthy",
                "version": self.version,
                "api_version": self.api_version,
                "release": True,
            },
        )

    def _pull(self, request: Request) -> Response:
        """`POST /docker/images/create`: pulls a published kit of `kits`."""
        reference = request.query.get("fromImage", "")
        if repository(reference) not in self.kits:
            return Response(200, lines=[{"error": f"pull access denied for {reference}"}])
        return Response(200, lines=[{"status": f"Status: Image is up to date for {reference}"}])

    def _export(self, request: Request) -> Response:
        """`GET /docker/images/export`: the image of a published kit of `kits`."""
        reference = request.query.get("name", "")
        kit = self.kits.get(repository(reference))
        if kit is None:
            return _message(404, f"No such image: {reference}")
        return Response(200, raw=kit.export(), content_type="application/x-tar")

    def _setting(self, request: Request) -> Response:
        """`GET /daemon/settings/{key}`: a setting of `settings`."""
        key = unquote(request.params["key"])
        if key not in self.settings:
            return _message(404, f"unknown setting {key}")
        value = self.settings[key]
        kind = {bool: "bool", int: "int", list: "list"}.get(type(value), "string")
        return Response(
            200, {"key": key, "value": value, "default": value, "source": "default", "type": kind}
        )

    def _known(self, request: Request, answer: Callable[[dict[str, Any]], Any]) -> Response:
        """`answer` for the sandbox of the request, or a 404."""
        name = request.params["name"]
        sandbox = self.sandboxes.get(name)
        if sandbox is None:
            return _message(404, f'sandbox "{name}" not found')
        return Response(200, answer(sandbox))

    def _inspect(self, request: Request) -> Response:
        """`GET /sandbox/{name}`."""
        return self._known(request, lambda sandbox: sandbox)

    def _create(self, request: Request) -> Response:
        """`POST /sandbox`: the sandbox runs right after creation."""
        body = request.json() or {}
        name = body.get("name", "")
        if name in self.sandboxes:
            return _message(409, f'sandbox "{name}" already exists')
        if body.get("additional_workspaces") and not body.get("workspace"):
            # As the daemon answers, before anything is created.
            return _message(400, "additional_workspaces requires a primary workspace")
        sandbox = {
            "id": str(uuid.uuid4()),
            "name": name,
            "agent": body.get("agent", "shell"),
            "status": "running",
            "workspace": body.get("workspace") or "",
            "cpus": body.get("cpus"),
            "memory": body.get("memory"),
            "ports": body.get("ports", []),
            "labels": {},
            "request": body,
        }
        self.sandboxes[name] = sandbox
        created = {k: sandbox[k] for k in ("id", "name", "agent", "status", "workspace")}
        return Response(
            200, lines=[{"progress": "   ✓ fake kit image ready\n"}, {"result": created}]
        )

    def _delete(self, request: Request) -> Response:
        """`DELETE /sandbox/{name}`: only the sandbox of the identifier `expected_id`.

        Another identifier is a `409 sandbox_identity_changed`, as the daemon answers: the
        sandbox of that name was made by someone else, and stays.
        """
        name = request.params["name"]
        sandbox = self.sandboxes.get(name)
        if sandbox is None:
            return _message(404, f'sandbox "{name}" not found', "sandbox_not_found")
        expected = request.query.get("expected_id")
        if expected is not None and expected != sandbox["id"]:
            return _message(
                409,
                f'sandbox "{name}" is not the sandbox {expected}',
                "sandbox_identity_changed",
            )
        del self.sandboxes[name]
        self._release(name)
        for key in [key for key in self.files if key[0] == name]:
            del self.files[key]
        return Response(200, {"message": f'sandbox "{name}" deleted'})

    def _set_status(self, request: Request, status: str) -> Response:
        """`POST /sandbox/{name}/start` and `/stop`."""
        response = self._known(request, lambda sandbox: sandbox.update(status=status) or sandbox)
        if status == "stopped":
            self._release(request.params["name"])
        return response

    def _session(self, request: Request) -> Response:
        """`GET /sandbox/{name}/session`: held until the client leaves."""
        if request.params["name"] not in self.sandboxes:
            return _message(404, f'sandbox "{request.params["name"]}" not found')
        return Response(200, hold=True)

    async def _exec_route(self, request: Request) -> Response:
        """`POST /sandbox/{name}/exec`."""
        name = request.params["name"]
        if name not in self.sandboxes:
            return _message(404, f'sandbox "{name}" not found')
        outcome = self._exec(name, list((request.json() or {}).get("cmd", [])))
        output = await outcome if asyncio.iscoroutine(outcome) else outcome
        return Response(200, output.model_dump())  # type: ignore[union-attr]

    def _attach(self, request: Request) -> Response:
        """`POST /sandbox/{name}/exec/attach`: the command, attached."""
        body = request.json() or {}
        return self._execution(request, list(body.get("cmd", [])), tty=bool(body.get("tty")))

    def _agent_session(self, request: Request) -> Response:
        """`POST /sandbox/{name}/agent/session`: the agent of the sandbox, with its arguments.

        The daemon starts a stopped sandbox for the session.
        """
        body = request.json() or {}
        sandbox = self.sandboxes.get(request.params["name"])
        if sandbox is not None:
            sandbox["status"] = "running"
        agent = str(sandbox["agent"]) if sandbox is not None else ""
        return self._execution(request, [agent, *body.get("args", [])], tty=bool(body.get("tty")))

    def _execution(self, request: Request, cmd: list[str], *, tty: bool) -> Response:
        """Starts an execution of `cmd` in the sandbox of the request, run by `on_exec`."""
        name = request.params["name"]
        if name not in self.sandboxes:
            return _message(404, f'sandbox "{name}" not found')
        exec_id = uuid.uuid4().hex
        self._executions[exec_id] = {"id": exec_id, "running": True, "exit_code": None}

        async def run() -> ExecOutput:
            outcome = self._exec(name, cmd)
            return await outcome if asyncio.iscoroutine(outcome) else outcome  # type: ignore[return-value]

        return _Attached(101, exec_id=exec_id, tty=tty, run=run)

    def _exec_inspect(self, request: Request) -> Response:
        """`GET /sandbox/{name}/exec/{exec_id}`: the state of an attached execution."""
        execution = self._executions.get(request.params["exec_id"])
        if execution is None:
            return _message(404, f'execution "{request.params["exec_id"]}" not found')
        return Response(200, execution)

    def _resize(self, request: Request) -> Response:
        """`POST /sandbox/{name}/exec/{exec_id}/resize`: a `409` once the command has ended.

        The executions of the fake end as soon as their output is sent.
        """
        execution = self._executions.get(request.params["exec_id"])
        if execution is None:
            return _message(404, f'execution "{request.params["exec_id"]}" not found')
        if not execution["running"]:
            return _message(409, "the execution is not running", "exec_not_running")
        return Response(200, {})

    def _put_files(self, request: Request) -> Response:
        """`PUT /sandbox/{name}/files`: the files of the archive go in `files`.

        They land under the directory `path` of the query.
        """
        name = request.params["name"]
        if name not in self.sandboxes:
            return _message(404, f'sandbox "{name}" not found')
        directory = PurePosixPath(request.query.get("path", "/"))
        with tarfile.open(fileobj=io.BytesIO(request.body)) as archive:
            for member in archive.getmembers():
                extracted = archive.extractfile(member) if member.isfile() else None
                if extracted is not None:
                    self.files[(name, str(directory / member.name))] = extracted.read()
        return Response(200, {"message": "files copied"})

    def _get_files(self, request: Request) -> Response:
        """`GET /sandbox/{name}/files`: `path`, archived as `docker cp` does.

        The last component of the path is the root of the archive.
        """
        name = request.params["name"]
        if name not in self.sandboxes:
            return _message(404, f'sandbox "{name}" not found')
        path = PurePosixPath(request.query.get("path", "/"))
        entries = {
            str(PurePosixPath(path.name) / PurePosixPath(file).relative_to(path)): data
            for (sandbox, file), data in self.files.items()
            if sandbox == name and PurePosixPath(file).is_relative_to(path)
        }
        if not entries:
            return _message(404, f"{path}: no such file or directory")
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for entry, data in sorted(entries.items()):
                info = tarfile.TarInfo(entry.removesuffix("/."))
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        return Response(200, raw=buffer.getvalue(), content_type="application/x-tar")

    def _credentials(self, request: Request) -> Response:
        """`POST /sandbox/{name}/credentials`."""
        return self._known(request, lambda sandbox: {"message": "Credentials updated"})

    def _rules(self, request: Request) -> Response:
        """`GET /policy/network/rules`."""
        return Response(200, {"governance_active": False, "rules": self.rules})

    def _apply_rules(self, request: Request) -> Response:
        """`POST /policy/network/rules`: every change applies."""
        results = []
        for change in (request.json() or {}).get("actions", []):
            created = []
            for resource in change.get("resources", []):
                rule_id = str(uuid.uuid4())
                created.append(
                    {
                        "rule_id": rule_id,
                        "resource": resource,
                        "protocols": change.get("protocols", []),
                    }
                )
                self.rules.append(
                    {
                        "id": rule_id,
                        "name": rule_id,
                        "decision": "deny" if "deny" in change["action"] else "allow",
                        "resources": [resource],
                        "sandbox_id": change.get("sandbox_id"),
                        "editable": True,
                    }
                )
            results.append(
                {
                    "action": change["action"],
                    "resources": change.get("resources", []),
                    "sandbox_id": change.get("sandbox_id"),
                    "created": created,
                }
            )
        return Response(200, {"results": results})


def _compile(pattern: str) -> re.Pattern[str]:
    """A route pattern such as `/sandbox/{name}/exec` as a regular expression."""
    regex = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^/]+)", re.escape(pattern))
    return re.compile(regex)


async def _read_request(reader: asyncio.StreamReader) -> Request | None:
    """Reads one HTTP/1.1 request, or `None` at the end of the connection."""
    line = await reader.readline()
    if not line:
        return None
    method, target, _ = line.decode("latin-1").split(" ", 2)
    headers: dict[str, str] = {}
    while (header := await reader.readline()) not in (b"\r\n", b"\n", b""):
        name, _, value = header.decode("latin-1").partition(":")
        headers[name.strip().lower()] = value.strip()
    body = b""
    if headers.get("transfer-encoding", "").lower() == "chunked":
        while True:
            size = int((await reader.readline()).split(b";")[0], 16)
            if size == 0:
                await reader.readline()
                break
            body += await reader.readexactly(size)
            await reader.readline()
    elif length := int(headers.get("content-length", "0")):
        body = await reader.readexactly(length)
    url = urlsplit(target)
    query = {key: values[-1] for key, values in parse_qs(url.query).items()}
    return Request(method.upper(), url.path, query, headers, body)
