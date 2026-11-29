//! The kit cache of the crate: the package of a composition, made once, then
//! reused while it suits the daemon.
//!
//! A composition is its base kit, its arguments and its mixins, the text of
//! their descriptors included, so that a mixin changed is made again; the
//! crate keys the packages it forges apart from those the CLI compiles. Each
//! composition is made by one caller at a time, whatever the event loop of
//! the callers, behind a lock of the crate.

use std::path::{Path, PathBuf};

use pyo3::prelude::*;

use super::compiler::{CompileJob, KitCompiler};
use super::forge::KitForge;
use super::package::KitPackage;
use crate::error::kit_to_py;

/// Kit packages kept by composition, in memory and, given a directory, in
/// one directory per composition under it.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitCache {
    /// The cache of the crate.
    pub(crate) inner: docker_sandbox_kit::KitCache,
}

#[pymethods]
impl KitCache {
    /// A cache in memory, or in the directory `dir` too.
    #[new]
    #[pyo3(signature = (dir=None))]
    fn new(dir: Option<PathBuf>) -> Self {
        let inner = docker_sandbox_kit::KitCache::new();
        Self {
            inner: match dir {
                Some(dir) => inner.with_dir(dir),
                None => inner,
            },
        }
    }

    /// The directory the packages are kept in, if any.
    #[getter]
    fn dir(&self) -> Option<PathBuf> {
        self.inner.dir().map(Path::to_path_buf)
    }

    /// The package of `forge`: the one kept while it suits the daemon, else
    /// one forged, then kept.
    fn package<'py>(&self, py: Python<'py>, forge: &KitForge) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let forge = forge.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .package(&forge)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }

    /// The package of `forge`, forged again in place of the one kept.
    fn refresh<'py>(&self, py: Python<'py>, forge: &KitForge) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let forge = forge.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .refresh(&forge)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }

    /// The package of `job`, compiled by `compiler`: the one kept while it
    /// suits the daemon (compiled by the `sbx` version it runs), else one
    /// compiled, then kept; with a directory, under it, in place of the
    /// output of the job.
    fn compiled<'py>(
        &self,
        py: Python<'py>,
        compiler: &KitCompiler,
        job: &CompileJob,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let compiler = compiler.inner.clone();
        let job = job.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .compiled(&compiler, &job)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }

    /// The package of `job`, compiled again in place of the one kept.
    fn recompile<'py>(
        &self,
        py: Python<'py>,
        compiler: &KitCompiler,
        job: &CompileJob,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let compiler = compiler.inner.clone();
        let job = job.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .recompile(&compiler, &job)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }
}
