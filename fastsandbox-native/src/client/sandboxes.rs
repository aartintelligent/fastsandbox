//! The collection of sandboxes: listed, looked up and created, the stream of
//! a creation included.

use docker_sandbox::sandbox::{CreateEvent, CreateRequest};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::client::stream::ItemStream;
use crate::convert::{from_py, serde_future, to_py};

/// The collection of sandboxes.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct Sandboxes {
    /// The handle of the library.
    pub(super) inner: docker_sandbox::sandbox::Sandboxes,
}

#[pymethods]
impl Sandboxes {
    /// Every sandbox.
    fn list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.list().await })
    }

    /// The sandbox `name`; `NotFoundError` when there is none.
    fn get<'py>(&self, py: Python<'py>, name: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.get(&name).await })
    }

    /// The sandbox `name`, or `None`.
    fn find<'py>(&self, py: Python<'py>, name: String) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        serde_future(py, async move { inner.find(&name).await })
    }

    /// Creates a sandbox from a creation request and waits for the result.
    fn create<'py>(
        &self,
        py: Python<'py>,
        request: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let request: CreateRequest = from_py(request)?;
        let inner = self.inner.clone();
        serde_future(py, async move { inner.create(&request).await })
    }

    /// Creates a sandbox, streaming its progress: items are
    /// `{"type": "progress" | "result" | "error" | "unknown", ...}`.
    fn create_stream<'py>(
        &self,
        py: Python<'py>,
        request: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let request: CreateRequest = from_py(request)?;
        let inner = self.inner.clone();
        crate::convert::class_future(py, async move {
            inner
                .create_stream(&request)
                .await
                .map(|stream| ItemStream::new(stream, create_event))
        })
    }
}

/// The creation request of the sandbox `name` for the agent `agent`, as a
/// kit forger assembles one: no kit yet, the images pulled when missing.
#[pyfunction]
pub(crate) fn request_for_agent(
    py: Python<'_>,
    name: String,
    agent: String,
) -> PyResult<Py<PyAny>> {
    to_py(py, &CreateRequest::for_agent(name, agent))
}

/// The creation event of one line of the stream of a creation, as the
/// daemon sends it, or `None` for a blank line.
///
/// # Errors
///
/// Raises `ProtocolError` for a line that is not JSON, or a `result` line
/// that describes no sandbox.
#[pyfunction]
pub(crate) fn parse_create_line(py: Python<'_>, line: &str) -> PyResult<Option<Py<PyAny>>> {
    CreateEvent::parse_line(line)
        .map_err(crate::error::to_py)?
        .map(|event| create_event(py, event))
        .transpose()
}

/// A creation event as a tagged dictionary.
fn create_event(py: Python<'_>, event: CreateEvent) -> PyResult<Py<PyAny>> {
    let item = PyDict::new(py);
    match event {
        CreateEvent::Progress(message) => {
            item.set_item("type", "progress")?;
            item.set_item("message", message)?;
        }
        CreateEvent::Result(created) => {
            item.set_item("type", "result")?;
            item.set_item("created", to_py(py, &*created)?)?;
        }
        CreateEvent::Error(message) => {
            item.set_item("type", "error")?;
            item.set_item("message", message)?;
        }
        CreateEvent::Unknown(raw) => {
            item.set_item("type", "unknown")?;
            item.set_item("raw", to_py(py, &raw)?)?;
        }
        other => {
            item.set_item("type", "unknown")?;
            item.set_item("raw", format!("{other:?}"))?;
        }
    }
    Ok(item.into_any().unbind())
}
