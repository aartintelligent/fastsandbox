//! The MCP gateway settings of the daemon.

use docker_sandbox::mcp::McpServerCheck;
use pyo3::prelude::*;

use crate::convert::{from_py, serde_future};

/// The MCP gateway settings of the daemon.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Mcp {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::mcp::Mcp,
}

#[pymethods]
impl Mcp {
    /// How the gateway runs MCP servers.
    fn gateway_mode<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.gateway_mode().await })
    }

    /// Whether an MCP server definition can be registered.
    fn check_registration<'py>(
        &self,
        py: Python<'py>,
        server: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let server: McpServerCheck = from_py(server)?;
        let inner = self.inner.clone();
        serde_future(py, async move { inner.check_registration(&server).await })
    }
}
