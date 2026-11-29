//! The kit forge: kit packages written without the `sbx` CLI, the base kit
//! rebuilt from its published image, the mixins written in Python or read
//! from their directories.

use std::collections::BTreeMap;
use std::path::PathBuf;

use docker_sandbox_kit::Mixin;
use pyo3::prelude::*;

use super::mixin::written;
use super::package::KitPackage;
use crate::client::Client;

/// A mixin given to the forge: one written in Python, or the directory of one.
#[derive(Debug, FromPyObject)]
pub(crate) enum MixinArg {
    /// The reference and the descriptor, in JSON, of a mixin written in
    /// Python.
    Written(String, String),
    /// The directory of a mixin, described by its `spec.yaml`.
    Dir(PathBuf),
}

impl MixinArg {
    /// The mixin of the crate, checked as the forge checks it.
    fn into_mixin(self) -> PyResult<Mixin> {
        match self {
            Self::Written(reference, descriptor) => written(reference, &descriptor),
            Self::Dir(dir) => Mixin::read(dir).map_err(crate::error::kit_to_py),
        }
    }
}

/// Forges kit packages without the `sbx` CLI, through the socket alone: the
/// base kit rebuilt from its published image, the mixins written in Python or
/// read from their directories.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitForge {
    /// The client of the daemon the packages are forged for.
    client: docker_sandbox::Client,
}

#[pymethods]
impl KitForge {
    /// A forge for the daemon of `client`.
    #[new]
    fn new(client: &Client) -> Self {
        Self {
            client: client.inner.clone(),
        }
    }

    /// Forges the published kit `base`, e.g. `docker.io/sbx/shell:latest`,
    /// with `mixins`, written in Python or directories, and kit `args`: in
    /// memory, or into the package directory `output` when given.
    ///
    /// # Errors
    ///
    /// Fails, before anything is sent, when a mixin directory cannot be read
    /// or a mixin holds a descriptor the forge refuses.
    #[pyo3(signature = (base, mixins=Vec::new(), args=BTreeMap::new(), output=None))]
    fn forge<'py>(
        &self,
        py: Python<'py>,
        base: String,
        mixins: Vec<MixinArg>,
        args: BTreeMap<String, String>,
        output: Option<PathBuf>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mut forge = docker_sandbox_kit::KitForge::new(self.client.clone()).with_base(base);
        for mixin in mixins {
            forge = forge.with_mixin(mixin.into_mixin()?);
        }
        for (name, value) in args {
            forge = forge.with_arg(name, value);
        }
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let package = match output {
                Some(dir) => forge.forge(dir).await,
                None => forge.build().await,
            };
            package
                .map(|inner| KitPackage { inner })
                .map_err(crate::error::kit_to_py)
        })
    }
}
