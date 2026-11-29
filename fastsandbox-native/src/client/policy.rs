//! The network policy of the daemon: its rules, their changes, the checks
//! of a host and the network log.

use docker_sandbox::policy::{NetworkCheck, RuleChange};
use pyo3::prelude::*;

use crate::convert::{from_py, serde_future, unit_future};

/// The network policy of the daemon.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Policy {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::policy::Policy,
}

#[pymethods]
impl Policy {
    /// Every network rule.
    fn rules<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.rules().await })
    }

    /// Applies rule changes; each result says whether it applied.
    fn apply<'py>(
        &self,
        py: Python<'py>,
        changes: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let changes: Vec<RuleChange> = from_py(changes)?;
        let inner = self.inner.clone();
        serde_future(py, async move { inner.apply(&changes).await })
    }

    /// Applies rule changes and fails on the first one that did not apply.
    fn apply_all<'py>(
        &self,
        py: Python<'py>,
        changes: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let changes: Vec<RuleChange> = from_py(changes)?;
        let inner = self.inner.clone();
        serde_future(py, async move { inner.apply_all(&changes).await })
    }

    /// Removes the rule `id`.
    fn remove_rule<'py>(&self, py: Python<'py>, id: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.remove_rule(&id).await })
    }

    /// What the policy decides for a host or an HTTP request.
    fn check<'py>(
        &self,
        py: Python<'py>,
        check: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let check: NetworkCheck = from_py(check)?;
        let inner = self.inner.clone();
        serde_future(py, async move { inner.check(&check).await })
    }

    /// The hosts sandboxes reached or were refused.
    fn log<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.log().await })
    }

    /// The governance profiles.
    fn profiles<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.profiles().await })
    }

    /// Whether the policy still needs its initial setup.
    fn setup_needed<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.setup_needed().await })
    }

    /// Reloads the policy.
    fn refresh<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.refresh().await })
    }
}

/// The host pattern `pattern`, as the daemon receives it, in one of the forms
/// the CLI accepts.
///
/// # Errors
///
/// Raises `InvalidHostPatternError` for a text in none of those forms: empty,
/// with spaces, a URL, a path, a bare `*`, an escaped glob character, a bare
/// IPv6 address, a port that is not one.
#[pyfunction]
pub(crate) fn host_pattern(pattern: String) -> PyResult<String> {
    docker_sandbox::policy::HostPattern::parse(pattern)
        .map(|host| host.as_str().to_owned())
        .map_err(crate::error::host_pattern_to_py)
}
