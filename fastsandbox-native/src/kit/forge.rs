//! The kit forge: kit packages written without the `sbx` CLI, the base kit
//! rebuilt from its published image, the mixins written in Python or read
//! from their directories.
//!
//! A [`KitForge`] is one composition for one daemon, as in the crate: its base
//! kit read as `sbx create <kit>` reads it ([`KitRef::base`]), its mixins and
//! its arguments. The kit cache takes it as it is.

use std::collections::BTreeMap;
use std::path::PathBuf;

use docker_sandbox_kit::KitRef;
use pyo3::prelude::*;

use super::mixin::MixinArg;
use super::package::KitPackage;
use crate::client::Client;
use crate::error::kit_to_py;

/// A composition to forge for the daemon of a client: its base kit, its
/// mixins and its arguments.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitForge {
    /// The forge of the crate.
    pub(super) inner: docker_sandbox_kit::KitForge,
}

#[pymethods]
impl KitForge {
    /// The composition of the base kit `base`, read as `sbx create <base>`
    /// reads it (an agent, an image, a directory or a Git repository), with
    /// `mixins`, given as text or written in Python, and the kit arguments
    /// `args`, for the daemon of `client`.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for a base kit the CLI would not read, a
    /// mixin that is not a directory or one the forge refuses, and
    /// `HostFileError` when a mixin directory cannot be read.
    #[new]
    #[pyo3(signature = (client, base, mixins=Vec::new(), args=BTreeMap::new()))]
    fn new(
        client: &Client,
        base: &str,
        mixins: Vec<MixinArg<'_>>,
        args: BTreeMap<String, String>,
    ) -> PyResult<Self> {
        let kit = KitRef::base(base).map_err(kit_to_py)?;
        let mut inner = docker_sandbox_kit::KitForge::new(client.inner.clone()).with_kit(kit);
        for mixin in mixins {
            inner = inner.with_mixin(mixin.into_mixin()?);
        }
        for (name, value) in args {
            inner = inner.with_arg(name, value);
        }
        Ok(Self { inner })
    }

    /// The composition of every kit of `package`, its base kit and its own
    /// mixins with their artifacts and images, then `mixins`, given as text
    /// or written in Python, for the daemon of `client`.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for a mixin that is not a directory or one
    /// the forge refuses, and `HostFileError` when a mixin directory cannot
    /// be read.
    #[staticmethod]
    #[pyo3(signature = (client, package, mixins=Vec::new()))]
    fn over_package(
        client: &Client,
        package: &KitPackage,
        mixins: Vec<MixinArg<'_>>,
    ) -> PyResult<Self> {
        let mut inner = docker_sandbox_kit::KitForge::new(client.inner.clone())
            .with_package(package.inner.clone());
        for mixin in mixins {
            inner = inner.with_mixin(mixin.into_mixin()?);
        }
        Ok(Self { inner })
    }

    /// The composition of the base kit of `package`, its first kit, its
    /// other kits and their images left out, then `mixins`, for the daemon
    /// of `client`.
    ///
    /// # Errors
    ///
    /// As `over_package`.
    #[staticmethod]
    #[pyo3(signature = (client, package, mixins=Vec::new()))]
    fn over_base_package(
        client: &Client,
        package: &KitPackage,
        mixins: Vec<MixinArg<'_>>,
    ) -> PyResult<Self> {
        let mut inner = docker_sandbox_kit::KitForge::new(client.inner.clone())
            .with_base_package(package.inner.clone());
        for mixin in mixins {
            inner = inner.with_mixin(mixin.into_mixin()?);
        }
        Ok(Self { inner })
    }

    /// Checks what can be checked before forging, without pulling or
    /// writing anything: the base kit, the arguments that name it, and the
    /// kit policy of the daemon.
    fn check<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner.check().await.map_err(kit_to_py)
        })
    }

    /// Forges the package in memory.
    fn build<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .build()
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }

    /// Forges the package into the directory `output`, replacing a package
    /// already there.
    fn forge<'py>(&self, py: Python<'py>, output: PathBuf) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            inner
                .forge(output)
                .await
                .map(|inner| KitPackage { inner })
                .map_err(kit_to_py)
        })
    }
}
