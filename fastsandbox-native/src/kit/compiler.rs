//! The kit compiler: kits compiled into packages by the `sbx` CLI, run once
//! behind a capturing proxy.

use std::collections::BTreeMap;
use std::path::PathBuf;

use docker_sandbox_kit::CompileJob;
use pyo3::prelude::*;

use super::package::KitPackage;
use crate::client::Client;
use crate::convert::optional_duration;

/// Compiles kits into packages by running the `sbx` CLI once behind a
/// capturing proxy.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitCompiler {
    /// The compiler of the library.
    inner: docker_sandbox_kit::KitCompiler,
}

#[pymethods]
impl KitCompiler {
    /// A compiler that runs the `sbx` program `sbx`, for the daemon of
    /// `client`, with its scratch files in `work_dir`; `timeout` (seconds)
    /// bounds a compilation.
    #[new]
    #[pyo3(signature = (sbx, client, work_dir, timeout=None))]
    fn new(
        sbx: PathBuf,
        client: &Client,
        work_dir: PathBuf,
        timeout: Option<f64>,
    ) -> PyResult<Self> {
        let mut inner = docker_sandbox_kit::KitCompiler::new(sbx, client.inner.clone(), work_dir);
        if let Some(timeout) = optional_duration(timeout)? {
            inner = inner.with_timeout(timeout);
        }
        Ok(Self { inner })
    }

    /// Compiles the kit `base`, with `mixins` and kit `args`, into the
    /// package directory `output`.
    #[pyo3(signature = (base, output, mixins=Vec::new(), args=BTreeMap::new()))]
    fn compile<'py>(
        &self,
        py: Python<'py>,
        base: String,
        output: PathBuf,
        mixins: Vec<String>,
        args: BTreeMap<String, String>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mut job = CompileJob::new(base, output);
        for mixin in mixins {
            job = job.with_mixin(mixin);
        }
        for (name, value) in args {
            job = job.with_arg(name, value);
        }
        let inner = self.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .compile(&job)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(crate::error::kit_to_py)
        })
    }
}
