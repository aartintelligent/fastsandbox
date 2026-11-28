//! The event stream of the daemon.

use pyo3::prelude::*;

use crate::client::stream::ItemStream;
use crate::convert::to_py;

/// The event stream of the daemon.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Events {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::event::Events,
}

#[pymethods]
impl Events {
    /// Every event: the current state replayed, a `sync` event, then the
    /// live events.
    fn subscribe<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        crate::convert::class_future(py, async move {
            inner
                .subscribe()
                .await
                .map(|stream| ItemStream::new(stream, |py, event| to_py(py, &event)))
        })
    }

    /// The live events only, after the `sync` event.
    fn subscribe_live<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        crate::convert::class_future(py, async move {
            inner
                .subscribe_live()
                .await
                .map(|stream| ItemStream::new(stream, |py, event| to_py(py, &event)))
        })
    }
}
