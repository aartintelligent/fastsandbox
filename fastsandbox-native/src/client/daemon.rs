//! The daemon itself: its health, information, settings, log levels and
//! disk usage.

use pyo3::prelude::*;
use serde_json::Value;

use crate::convert::{from_py, serde_future, unit_future};

/// The daemon: health, information, settings, log levels and disk usage.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Daemon {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::daemon::Daemon,
}

#[pymethods]
impl Daemon {
    /// The current health of the daemon.
    fn health<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.health().await })
    }

    /// Version and build information.
    fn info<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.info().await })
    }

    /// Every setting with its value.
    fn settings<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.settings().await })
    }

    /// The setting `key`.
    fn setting<'py>(&self, py: Python<'py>, key: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.setting(&key).await })
    }

    /// Sets `key` to `value`, any JSON value.
    fn set_setting<'py>(
        &self,
        py: Python<'py>,
        key: String,
        value: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let value: Value = from_py(value)?;
        let inner = self.inner.clone();
        serde_future(py, async move { inner.set_setting(&key, value).await })
    }

    /// Resets `key` to its default.
    fn unset_setting<'py>(&self, py: Python<'py>, key: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.unset_setting(&key).await })
    }

    /// The log level of every target.
    fn log_levels<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.log_levels().await })
    }

    /// Sets the log level of `target`.
    fn set_log_level<'py>(
        &self,
        py: Python<'py>,
        target: String,
        level: String,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(
            py,
            async move { inner.set_log_level(&target, &level).await },
        )
    }

    /// Disk usage of images, containers and volumes.
    fn disk_usage<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.disk_usage().await })
    }

    /// The internal state the daemon reports for debugging.
    fn debug_state<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.debug_state().await })
    }

    /// The diagnostics the daemon collects.
    fn diagnostics<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.diagnostics().await })
    }
}
