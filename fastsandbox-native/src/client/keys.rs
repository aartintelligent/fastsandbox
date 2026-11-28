//! API keys a sandbox uses without holding them: a placeholder in the
//! sandbox, the key written in its place by the proxy.
//!
//! A [`ProxiedKey`] holds its value on the Rust side: Python reads its
//! variable, its hosts and its placeholder, never the key, which only travels
//! over the socket, to the daemon.

use pyo3::prelude::*;

use crate::kit::KitPackage;

/// An API key the proxy of a sandbox writes in place of its placeholder, in
/// the requests to its hosts.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct ProxiedKey {
    /// The key of the crate.
    pub(crate) inner: docker_sandbox::sandbox::ProxiedKey,
}

#[pymethods]
impl ProxiedKey {
    /// The key `value`, read by the agent from the variable `env`, for
    /// `hosts`; its placeholder is generated.
    ///
    /// # Errors
    ///
    /// Raises `InvalidRequestError` for a variable that is not one, or no
    /// host.
    #[new]
    fn new(env: String, hosts: Vec<String>, value: String) -> PyResult<Self> {
        docker_sandbox::sandbox::ProxiedKey::new(env, hosts, value)
            .map(|inner| Self { inner })
            .map_err(crate::error::to_py)
    }

    /// The key `value` of the service `service`, read from the variable
    /// `env`, for the hosts the kits of `package` inject the key of that
    /// service into.
    ///
    /// # Errors
    ///
    /// Raises `InvalidRequestError` when no kit of the package declares the
    /// service, or for a variable that is not one.
    #[staticmethod]
    fn for_service(
        package: &KitPackage,
        service: &str,
        env: String,
        value: String,
    ) -> PyResult<Self> {
        docker_sandbox::sandbox::ProxiedKey::for_service(&package.inner, service, env, value)
            .map(|inner| Self { inner })
            .map_err(crate::error::to_py)
    }

    /// The variable of the sandbox holding the placeholder.
    #[getter]
    fn env(&self) -> &str {
        self.inner.env()
    }

    /// The hosts the key is written for.
    #[getter]
    fn hosts(&self) -> Vec<String> {
        self.inner.hosts().to_vec()
    }

    /// What the sandbox holds in place of the key.
    #[getter]
    fn placeholder(&self) -> &str {
        self.inner.placeholder()
    }

    fn __repr__(&self) -> String {
        format!(
            "ProxiedKey(env={:?}, hosts={:?})",
            self.inner.env(),
            self.inner.hosts()
        )
    }
}
