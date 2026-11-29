//! The images of the daemon: listed, inspected, pulled, loaded and removed.

use std::path::PathBuf;

use pyo3::prelude::*;

use crate::client::stream::ItemStream;
use crate::convert::{payload, serde_future, to_bytes, to_py, unit_future};

/// The images of the daemon.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Images {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::image::Images,
}

#[pymethods]
impl Images {
    /// Every image, untagged ones included.
    fn list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.list().await })
    }

    /// The details of `reference`.
    fn inspect<'py>(&self, py: Python<'py>, reference: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.inspect(&reference).await })
    }

    /// Whether `reference` is present.
    fn exists<'py>(&self, py: Python<'py>, reference: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.exists(&reference).await })
    }

    /// The local metadata of `reference`.
    fn local_metadata<'py>(
        &self,
        py: Python<'py>,
        reference: String,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.local_metadata(&reference).await })
    }

    /// Pulls `reference` and waits for the end of the pull.
    fn pull<'py>(&self, py: Python<'py>, reference: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.pull(&reference).await })
    }

    /// Pulls `reference`, streaming its progress.
    fn pull_stream<'py>(&self, py: Python<'py>, reference: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        crate::convert::class_future(py, async move {
            inner
                .pull_stream(&reference)
                .await
                .map(|stream| ItemStream::new(stream, |py, item| to_py(py, &item)))
        })
    }

    /// Loads an image archive (`docker save` format).
    fn load<'py>(&self, py: Python<'py>, archive: &[u8]) -> PyResult<Bound<'py, PyAny>> {
        let archive = payload(archive);
        let inner = self.inner.clone();
        unit_future(py, async move { inner.load(archive).await })
    }

    /// Loads an image archive from a file of the host.
    fn load_file<'py>(&self, py: Python<'py>, path: PathBuf) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.load_file(&path).await })
    }

    /// Exports `reference` as an image archive.
    fn export<'py>(&self, py: Python<'py>, reference: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        crate::convert::mapped_future(
            py,
            async move { inner.export(&reference).await },
            |py, data| Ok(to_bytes(py, &data)),
        )
    }

    /// Exports `reference` as an image archive, streamed: an async iterator
    /// of the chunks of the archive, as the daemon sends them.
    fn export_stream<'py>(
        &self,
        py: Python<'py>,
        reference: String,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        crate::convert::class_future(py, async move {
            inner
                .export_stream(&reference)
                .await
                .map(|stream| ItemStream::new(stream, |py, chunk| Ok(to_bytes(py, &chunk))))
        })
    }

    /// Removes `reference`.
    fn remove<'py>(&self, py: Python<'py>, reference: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        unit_future(py, async move { inner.remove(&reference).await })
    }
}
