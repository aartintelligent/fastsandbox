//! The kit compiler: kits compiled into packages by the `sbx` CLI, run once
//! behind a capturing proxy, and the jobs it compiles.

use std::collections::BTreeMap;
use std::path::PathBuf;

use pyo3::prelude::*;

use super::mixin::{MixinArg, written};
use super::package::KitPackage;
use crate::client::Client;
use crate::convert::optional_duration;
use crate::error::kit_to_py;

/// A composition for the `sbx` CLI to compile, and the directory of its
/// package.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct CompileJob {
    /// The job of the crate.
    pub(super) inner: docker_sandbox_kit::CompileJob,
}

#[pymethods]
impl CompileJob {
    /// The composition of the kit `base` and `mixins`, with the kit arguments
    /// `args`, as `sbx create` takes them, compiled into the package
    /// directory `output`. A mixin given as text goes to the CLI as it is
    /// (`--kit`); one written in Python, in its JSON form, is written into a
    /// directory of the work directory of the compiler, given to the CLI, and
    /// removed with it.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for a mixin written in Python the crate
    /// refuses.
    #[new]
    #[pyo3(signature = (base, output, mixins=Vec::new(), args=BTreeMap::new()))]
    fn new(
        base: String,
        output: PathBuf,
        mixins: Vec<MixinArg<'_>>,
        args: BTreeMap<String, String>,
    ) -> PyResult<Self> {
        let mut inner = docker_sandbox_kit::CompileJob::new(base, output);
        for mixin in mixins {
            inner = match mixin {
                MixinArg::Text(text) => inner.with_mixin(text),
                MixinArg::Written(form) => inner.with_mixin_spec(written(&form)?),
            };
        }
        for (name, value) in args {
            inner = inner.with_arg(name, value);
        }
        Ok(Self { inner })
    }
}

/// Compiles kits into packages by running the `sbx` CLI once behind a
/// capturing proxy.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitCompiler {
    /// The compiler of the crate.
    pub(super) inner: docker_sandbox_kit::KitCompiler,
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

    /// Compiles `job` into the package directory of the job.
    fn compile<'py>(&self, py: Python<'py>, job: &CompileJob) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let job = job.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .compile(&job)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }
}
