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
pub(super) fn written(form: &Bound<'_, PyAny>) -> PyResult<Mixin> {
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

/// An MCP server as it crosses the boundary: its name, the URL of its
/// endpoint, and the variable of its bearer token, if it takes one.
type ServerParts = (String, String, Option<String>);

/// The MCP server named `name` that a process of the host serves on `port` of
/// its loopback: its name, its URL as the sandbox reaches it, and the
/// variable of its bearer token.
#[pyfunction]
pub(crate) fn mcp_host_server(name: String, port: u16) -> ServerParts {
    let server = McpServer::host(name, port);
    (
        server.name().to_owned(),
        // A server of the host is always reached at a URL.
        server.url().unwrap_or_default().to_owned(),
        server.token_env().map(str::to_owned),
    )
}

/// The mixin that registers `servers` in the configuration of the agent
/// named `agent`, built by the crate, in its JSON form.
///
/// # Errors
///
/// Raises `InvalidKitError` for an agent `sbx` does not know or one without an
/// MCP adapter, no server, two servers of the same name, or a name, a URL or
/// a variable the crate refuses.
#[pyfunction]
pub(crate) fn mcp_mixin(
    py: Python<'_>,
    agent: &str,
    servers: Vec<ServerParts>,
) -> PyResult<Py<PyAny>> {
    let agent: Agent = agent.parse().map_err(kit_to_py)?;
    let servers = servers.into_iter().map(|(name, url, token_env)| {
        let server = McpServer::remote(name, url);
        match token_env {
            Some(env) => server.with_bearer_env(env),
            None => server,
        }
    });
    let mixin = Mixin::mcp(agent, servers).map_err(kit_to_py)?;
    to_py(py, &mixin)
}
