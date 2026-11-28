//! Mixins written in Python, checked and read by the crate, and the mixins it
//! builds for MCP servers.
//!
//! A mixin written in Python crosses the boundary as its reference and its
//! descriptor in JSON: the crate checks it, as it checks those it reads from
//! a directory, so that its rules are written once. So do the mixins it
//! builds for MCP servers, which cross it as their name, URL and token
//! variable.

use std::path::PathBuf;

use docker_sandbox_kit::{Agent, KitDescriptor, McpServer, Mixin};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The mixin of the JSON `descriptor`, listed under `reference`, checked as
/// the forge checks it.
pub(super) fn written(reference: String, descriptor: &str) -> PyResult<Mixin> {
    let value = serde_json::from_str(descriptor)
        .map_err(|error| PyValueError::new_err(format!("descriptor is not JSON: {error}")))?;
    let descriptor = KitDescriptor::from_json(value).map_err(crate::error::kit_to_py)?;
    Mixin::new(reference, descriptor).map_err(crate::error::kit_to_py)
}

/// Checks the mixin of the JSON `descriptor`, listed under `reference`, as
/// the forge checks it.
///
/// # Errors
///
/// Raises `InvalidKitError` when the forge would refuse the mixin.
#[pyfunction]
pub(crate) fn check_mixin(reference: String, descriptor: &str) -> PyResult<()> {
    written(reference, descriptor).map(drop)
}

/// The mixin of the directory `dir`: its reference, the canonical path of the
/// directory, and its descriptor in JSON.
///
/// # Errors
///
/// Raises when the directory or its `spec.yaml` cannot be read, and
/// `InvalidKitError` when the forge would refuse the descriptor.
#[pyfunction]
pub(crate) fn read_mixin(dir: PathBuf) -> PyResult<(String, String)> {
    Mixin::read(dir)
        .map(|mixin| parts(&mixin))
        .map_err(crate::error::kit_to_py)
}

/// The reference of `mixin` and its descriptor in JSON, as Python receives
/// them.
fn parts(mixin: &Mixin) -> (String, String) {
    (
        mixin.reference().to_owned(),
        mixin.descriptor().to_json().to_string(),
    )
}

/// The descriptor of the text of a `spec.yaml` written in JSON, in JSON.
///
/// # Errors
///
/// Raises `InvalidKitError` when the text is not JSON, or not a v3 mixin the
/// forge takes.
#[pyfunction]
pub(crate) fn parse_descriptor(text: &str) -> PyResult<String> {
    KitDescriptor::parse(text)
        .map(|descriptor| descriptor.to_json().to_string())
        .map_err(crate::error::kit_to_py)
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
/// named `agent`, built by the crate: its reference and its descriptor in
/// JSON.
///
/// # Errors
///
/// Raises `InvalidKitError` for an agent `sbx` does not know or one without an
/// MCP adapter, no server, two servers of the same name, or a name, a URL or
/// a variable the crate refuses.
#[pyfunction]
pub(crate) fn mcp_mixin(agent: &str, servers: Vec<ServerParts>) -> PyResult<(String, String)> {
    let agent: Agent = agent.parse().map_err(crate::error::kit_to_py)?;
    let servers = servers.into_iter().map(|(name, url, token_env)| {
        let server = McpServer::remote(name, url);
        match token_env {
            Some(env) => server.with_bearer_env(env),
            None => server,
        }
    });
    Mixin::mcp(agent, servers)
        .map(|mixin| parts(&mixin))
        .map_err(crate::error::kit_to_py)
}
