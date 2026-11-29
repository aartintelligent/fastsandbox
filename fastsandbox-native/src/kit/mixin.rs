//! Mixins and their descriptors, checked, read and written by the crate, and
//! the mixins it builds for MCP servers.
//!
//! A mixin crosses the boundary in its JSON form, `{"reference",
//! "descriptor"}`, the descriptor under the names of the v3 format. One
//! written in Python is made again by the crate, as it makes those it reads
//! from a directory, so that its rules are written once and a refusal is an
//! `InvalidKitError`. A mixin given as text is read as `sbx create --kit`
//! reads it ([`KitRef::mixin`]).

use std::path::PathBuf;

use docker_sandbox_kit::{Agent, KitDescriptor, KitRef, McpServer, Mixin};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::convert::{from_py, to_py};
use crate::error::kit_to_py;

/// A mixin as Python gives it to a composition: the text `sbx create --kit`
/// takes, or a mixin written in Python, in its JSON form.
#[derive(Debug, FromPyObject)]
pub(crate) enum MixinArg<'py> {
    /// A directory, an image, a ZIP file or a Git repository, as the CLI
    /// reads the text of `--kit`.
    Text(String),
    /// The JSON form of a mixin written in Python.
    Written(Bound<'py, PyAny>),
}

impl MixinArg<'_> {
    /// The mixin, read as the forge takes it: a directory read from its
    /// `spec.yaml`, a mixin written in Python made again by the crate.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for a text that names no directory, as the
    /// forge reads a mixin from its directory only, or a mixin the crate
    /// refuses, and `HostFileError` when a directory cannot be read.
    pub(super) fn into_mixin(self) -> PyResult<Mixin> {
        match self {
            Self::Text(text) => {
                let kit = KitRef::mixin(&text).map_err(kit_to_py)?;
                Mixin::from_ref(&kit).map_err(kit_to_py)
            }
            Self::Written(form) => written(&form),
        }
    }
}

/// The mixin of the JSON form `form`, made by the crate as it makes a mixin
/// written in code.
///
/// # Errors
///
/// Raises `InvalidKitError` when the crate refuses the descriptor or the
/// reference, and `ValueError` for a form without them.
pub(crate) fn written(form: &Bound<'_, PyAny>) -> PyResult<Mixin> {
    let form: Value = from_py(form)?;
    let field = |name: &str| {
        form.get(name)
            .cloned()
            .ok_or_else(|| PyValueError::new_err(format!("a mixin form holds a {name}")))
    };
    let reference = field("reference")?
        .as_str()
        .map(str::to_owned)
        .ok_or_else(|| PyValueError::new_err("the reference of a mixin is a string"))?;
    let descriptor = KitDescriptor::from_json(field("descriptor")?).map_err(kit_to_py)?;
    Mixin::new(reference, descriptor).map_err(kit_to_py)
}

/// Checks the mixin of the JSON form `form` as the forge checks it.
///
/// # Errors
///
/// Raises `InvalidKitError` when the forge would refuse the mixin.
#[pyfunction]
pub(crate) fn check_mixin(form: &Bound<'_, PyAny>) -> PyResult<()> {
    written(form).map(drop)
}

/// The mixin of the directory `dir`, in its JSON form, listed under the
/// canonical path of the directory.
///
/// # Errors
///
/// Raises `HostFileError` when the directory or its `spec.yaml` cannot be
/// read, and `InvalidKitError` when the forge would refuse the descriptor.
#[pyfunction]
pub(crate) fn read_mixin(py: Python<'_>, dir: PathBuf) -> PyResult<Py<PyAny>> {
    let mixin = Mixin::read(dir).map_err(kit_to_py)?;
    to_py(py, &mixin)
}

/// The mixin the text `text` names, read as `sbx create --kit` reads it, in
/// its JSON form: a directory, read from its `spec.yaml`.
///
/// # Errors
///
/// Raises `InvalidKitError` for a text that names no directory, an image, a
/// ZIP file or a Git repository, which only the CLI resolves, and
/// `HostFileError` when the directory cannot be read.
#[pyfunction]
pub(crate) fn mixin_from_ref(py: Python<'_>, text: &str) -> PyResult<Py<PyAny>> {
    let mixin = MixinArg::Text(text.to_owned()).into_mixin()?;
    to_py(py, &mixin)
}

/// The kit the text `text` names, as `sbx create <text>` reads a base kit, or
/// as `sbx create --kit <text>` reads a mixin when `mixin` is set: its kind,
/// `agent`, `image`, `local` or `git`, and what names it, the agent, the image,
/// the path (`~` expanded) or the repository. A kind a newer crate reads is
/// `other`, with the text as it is.
///
/// # Errors
///
/// Raises `InvalidKitError` for a text the CLI would not read: a name without
/// a slash that is not an agent `sbx` knows for a base kit, or that names no
/// directory for a mixin, and an empty text.
#[pyfunction]
#[pyo3(signature = (text, mixin=false))]
pub(crate) fn kit_ref(text: &str, mixin: bool) -> PyResult<(&'static str, String)> {
    let kit = if mixin {
        KitRef::mixin(text)
    } else {
        KitRef::base(text)
    };
    Ok(match kit.map_err(kit_to_py)? {
        KitRef::Agent(agent) => ("agent", agent.name().to_owned()),
        KitRef::Image(image) => ("image", image),
        KitRef::Local(path) => ("local", path.to_string_lossy().into_owned()),
        KitRef::Git(repository) => ("git", repository),
        _ => ("other", text.to_owned()),
    })
}

/// The base kit the text `text` names, read as `sbx create <kit>` reads it:
/// `agent` and its name, `image` and its reference, or `cli` and the text, for
/// a directory, a ZIP file or a Git repository, which only the CLI builds.
///
/// # Errors
///
/// Raises `InvalidKitError` for a name without a slash that is not an agent
/// `sbx` knows, and for an empty text.
#[pyfunction]
pub(crate) fn kit_base(text: &str) -> PyResult<(&'static str, String)> {
    Ok(match KitRef::base(text).map_err(kit_to_py)? {
        KitRef::Agent(agent) => ("agent", agent.name().to_owned()),
        KitRef::Image(image) => ("image", image),
        // A directory, a ZIP file, a Git repository, or a kind a newer crate
        // reads: the CLI builds them.
        _ => ("cli", text.to_owned()),
    })
}

/// Writes the mixin of the JSON form `form` into the directory `dir`, as the
/// CLI reads a local kit, and returns the mixin of that directory, in its JSON
/// form.
///
/// # Errors
///
/// Raises `InvalidKitError` when the crate refuses the mixin, and
/// `HostFileError` when the directory or its `spec.yaml` cannot be written or
/// read again.
#[pyfunction]
pub(crate) fn save_mixin(
    py: Python<'_>,
    form: &Bound<'_, PyAny>,
    dir: PathBuf,
) -> PyResult<Py<PyAny>> {
    let saved = written(form)?.save(dir).map_err(kit_to_py)?;
    to_py(py, &saved)
}

/// The descriptor of the text of a `spec.yaml` written in JSON, in its JSON
/// form.
///
/// # Errors
///
/// Raises `InvalidKitError` when the text is not JSON, or not a v3 mixin the
/// forge takes.
#[pyfunction]
pub(crate) fn parse_descriptor(py: Python<'_>, text: &str) -> PyResult<Py<PyAny>> {
    let descriptor = KitDescriptor::parse(text).map_err(kit_to_py)?;
    to_py(py, &descriptor)
}

/// An MCP server as it crosses the boundary: what makes it, and what the
/// crate makes of it, the URL the agent reaches it at and the variable of its
/// token.
#[derive(Debug, Deserialize, Serialize)]
struct ServerDescription {
    /// `host`, `remote` or `stdio`, as its JSON form names it.
    kind: String,
    /// Name the agent knows it under.
    name: String,
    /// URL of its endpoint, unless it is a stdio one.
    url: Option<String>,
    /// Variable of the sandbox holding its bearer token, if it takes one.
    token_env: Option<String>,
    /// Port of the loopback of the host, for a server of the host.
    port: Option<u16>,
    /// Program and arguments, for a stdio server; arguments given to a
    /// server reached at a URL otherwise.
    #[serde(default)]
    command: Vec<String>,
}

impl ServerDescription {
    /// The description of `server`, made from the JSON form `form`.
    fn of(server: &McpServer, form: &Value) -> Self {
        Self {
            kind: form["kind"].as_str().unwrap_or_default().to_owned(),
            name: server.name().to_owned(),
            url: server.url().map(str::to_owned),
            token_env: server.token_env().map(str::to_owned),
            port: form["port"]
                .as_u64()
                .and_then(|port| u16::try_from(port).ok()),
            command: form["command"]
                .as_array()
                .map(|command| {
                    command
                        .iter()
                        .filter_map(Value::as_str)
                        .map(str::to_owned)
                        .collect()
                })
                .unwrap_or_default(),
        }
    }

    /// The server of the crate the description makes, as its constructors
    /// make it: what it holds that the server does not take, a token for a
    /// stdio server or arguments for one reached at a URL, is kept for
    /// `Mixin::mcp` to refuse.
    fn server(self) -> PyResult<McpServer> {
        let missing = |what: &str| {
            PyValueError::new_err(format!(
                "the {} server {} has no {what}",
                self.kind, self.name
            ))
        };
        let (server, args) = match self.kind.as_str() {
            "host" => {
                let port = self.port.ok_or_else(|| missing("port"))?;
                (McpServer::host(&self.name, port), self.command)
            }
            "remote" => {
                let url = self.url.clone().ok_or_else(|| missing("url"))?;
                (McpServer::remote(&self.name, url), self.command)
            }
            "stdio" => {
                let mut command = self.command.into_iter();
                let program = command.next().ok_or_else(|| missing("program"))?;
                (McpServer::stdio(&self.name, program), command.collect())
            }
            other => {
                return Err(PyValueError::new_err(format!(
                    "{other:?} is not a kind of MCP server: host, remote or stdio"
                )));
            }
        };
        let server = match self.token_env {
            Some(env) if server.token_env() != Some(env.as_str()) => server.with_bearer_env(env),
            _ => server,
        };
        Ok(if args.is_empty() {
            server
        } else {
            server.with_args(args)
        })
    }
}

/// The MCP server of the crate the description `description` makes.
///
/// # Errors
///
/// Raises `ValueError` for a description that names no server.
pub(crate) fn mcp_server_of(description: &Bound<'_, PyAny>) -> PyResult<McpServer> {
    from_py::<ServerDescription>(description)?.server()
}

/// The MCP server of the JSON form `form`, `{"kind": "host", "name", "port"}`
/// and the like, described as the crate makes it.
///
/// # Errors
///
/// Raises `ValueError` for a form the crate does not read.
#[pyfunction]
pub(crate) fn mcp_server(py: Python<'_>, form: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    let form: Value = from_py(form)?;
    let server: McpServer = serde_json::from_value(form.clone())
        .map_err(|error| PyValueError::new_err(format!("not an MCP server: {error}")))?;
    to_py(py, &ServerDescription::of(&server, &form))
}

/// The JSON form of the MCP server `description`, as a spec holds it.
///
/// # Errors
///
/// Raises `InvalidKitError` for a server no JSON form describes: a stdio
/// server given a token, or a server reached at a URL given arguments.
#[pyfunction]
pub(crate) fn mcp_server_form(
    py: Python<'_>,
    description: &Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    let server = mcp_server_of(description)?;
    let form = serde_json::to_value(&server).map_err(|error| {
        kit_to_py(docker_sandbox_kit::Error::InvalidKit {
            kit: server.name().to_owned(),
            message: error.to_string(),
        })
    })?;
    to_py(py, &form)
}

/// The mixin that registers the servers `servers` in the configuration of
/// the agent named `agent`, built by the crate, in its JSON form.
///
/// # Errors
///
/// Raises `InvalidKitError` for an agent `sbx` does not know or one without an
/// MCP adapter, no server, two servers of the same name, a name, a URL or a
/// variable the crate refuses, a stdio server without a program or given a
/// token, or a server reached at a URL given arguments.
#[pyfunction]
pub(crate) fn mcp_mixin(
    py: Python<'_>,
    agent: &str,
    servers: Vec<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    let agent: Agent = agent.parse().map_err(kit_to_py)?;
    let servers = servers
        .into_iter()
        .map(|server| mcp_server_of(&server))
        .collect::<PyResult<Vec<_>>>()?;
    let mixin = Mixin::mcp(agent, servers).map_err(kit_to_py)?;
    to_py(py, &mixin)
}
