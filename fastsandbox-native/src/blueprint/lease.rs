//! The lease a launch returns: it owns the sandbox and its session.
//!
//! The lease of the crate is consumed by its shutdown and its detachment, so
//! it is held behind a lock until one of them takes it; what it says of the
//! sandbox, its creation, its agent, its report and the tokens of its MCP
//! servers, is read once, when the launch returns it. A lease dropped without
//! either closes its session: the sandbox stops and stays, as in the crate.

use std::collections::BTreeMap;
use std::sync::{Mutex, PoisonError};

use docker_sandbox::sandbox::Created;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

use crate::client::Sandbox;
use crate::client::exec::SessionGuard;
use crate::convert::to_py;
use crate::error::blueprint_to_py;
use crate::kit::KitAgent;

/// A sandbox launched from a spec, running while the lease holds its
/// session.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug)]
pub(crate) struct Lease {
    /// The lease of the crate, until it is shut down or detached.
    inner: Mutex<Option<docker_sandbox_blueprint::Lease>>,
    /// The sandbox.
    sandbox: docker_sandbox::sandbox::Sandbox,
    /// The answer of its creation.
    created: Created,
    /// The agent its base kit declares.
    agent: Option<docker_sandbox::kit::KitAgent>,
    /// What the launch did.
    report: docker_sandbox_blueprint::Report,
    /// The tokens of the MCP servers of the host, by server.
    tokens: BTreeMap<String, String>,
}

impl Lease {
    /// The lease of `lease`, what it says of its sandbox read now.
    pub(super) fn new(lease: docker_sandbox_blueprint::Lease) -> Self {
        let report = lease.report().clone();
        let tokens = report
            .mcp
            .iter()
            .filter_map(|server| {
                lease
                    .mcp_token(&server.name)
                    .map(|token| (server.name.clone(), token.expose_secret().to_owned()))
            })
            .collect();
        Self {
            sandbox: lease.sandbox().clone(),
            created: lease.created().clone(),
            agent: lease.agent().cloned(),
            report,
            tokens,
            inner: Mutex::new(Some(lease)),
        }
    }

    /// The lease of the crate, taken: no other call can shut it down or
    /// detach it.
    fn take(&self) -> PyResult<docker_sandbox_blueprint::Lease> {
        self.inner
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .take()
            .ok_or_else(|| PyRuntimeError::new_err("the lease is shut down or detached"))
    }
}

#[pymethods]
impl Lease {
    /// The sandbox: run commands in it, read and write its files.
    #[getter]
    fn sandbox(&self) -> Sandbox {
        Sandbox::new(self.sandbox.clone())
    }

    /// The answer of its creation, the credentials the daemon withholds
    /// included.
    #[getter]
    fn created(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        to_py(py, &self.created)
    }

    /// The agent the base kit declares, if any.
    #[getter]
    fn agent(&self) -> Option<KitAgent> {
        self.agent.clone().map(|inner| KitAgent { inner })
    }

    /// What the launch did, which never holds the value of a key or a token.
    #[getter]
    fn report(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        to_py(py, &self.report)
    }

    /// The token of the MCP server of the host named `server`, drawn at
    /// launch.
    fn mcp_token(&self, server: &str) -> Option<String> {
        self.tokens.get(server).cloned()
    }

    /// Whether the lease still owns the sandbox: neither shut down nor
    /// detached.
    #[getter]
    fn held(&self) -> bool {
        self.inner
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .is_some()
    }

    /// Closes the session and removes the sandbox, its network rules and its
    /// keys with it: the one the launch created, never another of its name.
    fn shutdown<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let lease = self.take()?;
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            lease.shutdown().await.map_err(blueprint_to_py)
        })
    }

    /// Gives the sandbox and its session to the program, which keeps the
    /// sandbox beyond the lease, and removes it.
    fn detach(&self) -> PyResult<(Sandbox, SessionGuard)> {
        let (sandbox, session) = self.take()?.detach();
        Ok((Sandbox::new(sandbox), SessionGuard::new(session)))
    }

    fn __repr__(&self) -> String {
        format!("Lease(sandbox={:?})", self.sandbox.name())
    }
}
