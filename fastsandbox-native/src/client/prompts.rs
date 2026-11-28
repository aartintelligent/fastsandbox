//! The approval prompts of the daemon.

use pyo3::prelude::*;

use crate::client::stream::ItemStream;
use crate::convert::{to_py, unit_future};

/// The approval prompts of the daemon.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Prompts {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::prompt::Prompts,
}

#[pymethods]
impl Prompts {
    /// The stream of prompts: the pending ones, then the new ones.
    fn subscribe<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        crate::convert::class_future(py, async move {
            inner
                .subscribe()
                .await
                .map(|stream| ItemStream::new(stream, |py, item| to_py(py, &item)))
        })
    }

    /// Answers the prompt `id` with the option `option_id`.
    fn respond<'py>(
        &self,
        py: Python<'py>,
        id: String,
        option_id: String,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.respond(&id, &option_id).await })
    }
}
