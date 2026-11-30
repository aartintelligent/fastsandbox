//! The client of the daemon, and the handles of the domains of `docker-sandbox`.
//!
//! [`Client`] is the connection. Each domain of the crate is a module of its
//! own, one class each, owning a clone of the handle of the crate, which shares
//! the connection settings of the client: clones are cheap. The daemon
//! (`daemon.rs`), the sandbox collection (`sandboxes.rs`), the handle of one
//! sandbox (`sandbox.rs`), which gathers what the crate spreads over its
//! domains, with its sessions (`exec.rs`) and its SSH tunnel (`ssh.rs`), the
//! images, the events, the network policy, the MCP gateway and the approval
//! prompts; `stream.rs` turns the streams of the crate into async iterators.

mod daemon;
mod events;
pub(crate) mod exec;
mod images;
mod keys;
mod mcp;
mod policy;
mod prompts;
mod sandbox;
mod sandboxes;
pub(crate) mod ssh;
pub(crate) mod stream;

pub(crate) use self::daemon::Daemon;
pub(crate) use self::events::Events;
pub(crate) use self::images::Images;
pub(crate) use self::keys::ProxiedKey;
pub(crate) use self::mcp::Mcp;
pub(crate) use self::policy::{Policy, host_pattern};
pub(crate) use self::prompts::Prompts;
pub(crate) use self::sandbox::Sandbox;
pub(crate) use self::sandboxes::{Sandboxes, parse_create_line, request_for_agent};

use std::path::PathBuf;

use docker_sandbox::VersionPolicy;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::convert::{optional_duration, to_py};

/// Connects to the daemon with the given settings (see `connect`).
pub(crate) fn connect<'py>(
    py: Python<'py>,
    socket: Option<PathBuf>,
    timeout: Option<f64>,
    long_operation_timeout: Option<f64>,
    version_policy: Option<&str>,
) -> PyResult<Bound<'py, PyAny>> {
    // Every client counts the tasks the crates run to their end in the one
    // the interpreter waits for as it exits.
    let mut builder =
        docker_sandbox::Client::builder().with_background(crate::runtime::background());
    if let Some(socket) = socket {
        builder = builder.with_socket(socket);
    }
    if let Some(timeout) = optional_duration(timeout)? {
        builder = builder.with_timeout(timeout);
    }
    if let Some(timeout) = optional_duration(long_operation_timeout)? {
        builder = builder.with_long_operation_timeout(timeout);
    }
    if let Some(policy) = version_policy {
        builder = builder.with_version_policy(parse_version_policy(policy)?);
    }
    crate::convert::class_future(py, async move {
        builder.connect().await.map(|inner| Client { inner })
    })
}

/// The version policy named by Python.
fn parse_version_policy(name: &str) -> PyResult<VersionPolicy> {
    match name {
        "strict" => Ok(VersionPolicy::Strict),
        "warn" => Ok(VersionPolicy::Warn),
        "ignore" => Ok(VersionPolicy::Ignore),
        other => Err(PyValueError::new_err(format!(
            "unknown version policy {other:?}: expected \"strict\", \"warn\" or \"ignore\""
        ))),
    }
}

/// A connection to the daemon: the entry point of every other handle.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Client {
    /// The client of the library.
    pub(crate) inner: docker_sandbox::Client,
}

#[pymethods]
impl Client {
    /// The socket the client talks to.
    #[getter]
    fn socket_path(&self) -> PathBuf {
        self.inner.socket_path().to_path_buf()
    }

    /// The health the daemon reported when the client connected.
    #[getter]
    fn health(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        to_py(py, self.inner.health())
    }

    /// The daemon itself: health, settings, log levels, disk usage.
    fn daemon(&self) -> Daemon {
        Daemon {
            inner: self.inner.daemon(),
        }
    }

    /// The collection of sandboxes: list, look up, create.
    fn sandboxes(&self) -> Sandboxes {
        Sandboxes {
            inner: self.inner.sandboxes(),
        }
    }

    /// The handle of the sandbox named `name`; nothing is checked until it
    /// is used.
    fn sandbox(&self, name: String) -> Sandbox {
        Sandbox::new(self.inner.sandbox(name))
    }

    /// The images of the daemon.
    fn images(&self) -> Images {
        Images {
            inner: self.inner.images(),
        }
    }

    /// The event stream of the daemon.
    fn events(&self) -> Events {
        Events {
            inner: self.inner.events(),
        }
    }

    /// The network policy.
    fn policy(&self) -> Policy {
        Policy {
            inner: self.inner.policy(),
        }
    }

    /// The MCP gateway settings.
    fn mcp(&self) -> Mcp {
        Mcp {
            inner: self.inner.mcp(),
        }
    }

    /// The approval prompts of the daemon.
    fn prompts(&self) -> Prompts {
        Prompts {
            inner: self.inner.prompts(),
        }
    }

    fn __repr__(&self) -> String {
        format!(
            "Client(socket_path={:?})",
            self.inner.socket_path().display().to_string()
        )
    }
}
