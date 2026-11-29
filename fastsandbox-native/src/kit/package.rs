//! Kit packages, and the agent their base kit describes.
//!
//! A kit package is what `sbx create` would send for a kit, replayed through
//! the socket alone: opened from its directory, compiled, or forged in memory.

use std::path::{Path, PathBuf};

use docker_sandbox::kit::{
    ImageArchive, KitAgent as LibAgent, KitPackage as LibPackage, PackageImage,
};
use docker_sandbox::sandbox::CreateRequest;
use pyo3::exceptions::PyIndexError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};
use serde_json::Value;

use crate::client::{Client, Sandbox};
use crate::convert::{from_py, serde_future, to_py};

/// A kit package: opened from its directory, compiled, or forged in memory.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitPackage {
    /// The package of the library.
    pub(crate) inner: LibPackage,
}

#[pymethods]
impl KitPackage {
    /// A package held in memory: the creation request `template`, whose
    /// `{{name}}` stands for the name of each sandbox, the metadata
    /// `metadata` (what `kit.json` holds, `None` for none) and the images
    /// `images`, `(reference, archive)` each, loaded under their reference
    /// when the daemon does not hold them yet.
    ///
    /// # Errors
    ///
    /// Raises `InvalidRequestError` when `template` or `metadata` is not a
    /// JSON object.
    #[staticmethod]
    #[pyo3(signature = (template, images, metadata=None))]
    fn in_memory(
        template: &Bound<'_, PyAny>,
        images: Vec<(String, Vec<u8>)>,
        metadata: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<Self> {
        let template: Value = from_py(template)?;
        let metadata: Value = metadata.map(from_py).transpose()?.unwrap_or(Value::Null);
        let images = images
            .into_iter()
            .map(|(reference, archive)| PackageImage::in_memory(reference, archive));
        LibPackage::in_memory(template, metadata, images)
            .map(|inner| Self { inner })
            .map_err(crate::error::to_py)
    }

    /// Opens the package compiled into `dir`.
    #[staticmethod]
    fn open(dir: PathBuf) -> PyResult<Self> {
        LibPackage::open(dir)
            .map(|inner| Self { inner })
            .map_err(crate::error::to_py)
    }

    /// The directory of the package, `None` for a package held in memory.
    #[getter]
    fn dir(&self) -> Option<PathBuf> {
        self.inner.dir().map(Path::to_path_buf)
    }

    /// The daemon API version the package was written for.
    #[getter]
    fn compiled_api(&self) -> Option<String> {
        self.inner.compiled_api().map(str::to_owned)
    }

    /// The `sbx` version the package was compiled with.
    #[getter]
    fn compiled_with(&self) -> Option<String> {
        self.inner.compiled_with().map(str::to_owned)
    }

    /// Whether the package suits the daemon of `client`: compiled by the
    /// `sbx` version it runs, or forged by this version of the crates for the
    /// API it speaks.
    fn suits(&self, client: &Client) -> bool {
        self.inner.suits(client.inner.health())
    }

    /// Writes the package into the directory `dir`, replacing a package
    /// already there, and returns the package of that directory.
    fn save(&self, dir: PathBuf) -> PyResult<Self> {
        self.inner
            .save(dir)
            .map(|inner| Self { inner })
            .map_err(crate::error::to_py)
    }

    /// The kit references of the package.
    #[getter]
    fn kit_refs(&self) -> Vec<String> {
        self.inner.kit_refs()
    }

    /// The agent the base kit describes, if any.
    #[getter]
    fn agent(&self) -> Option<KitAgent> {
        self.inner.agent().map(|inner| KitAgent { inner })
    }

    /// The kit artifacts, as the daemon receives them.
    #[getter]
    fn kit_artifacts(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        to_py(py, &self.inner.kit_artifacts())
    }

    /// The image archives of the package: `{"path", "reference", "size"}`, the
    /// size in bytes of an archive held in memory, or of its file.
    #[getter]
    fn images(&self, py: Python<'_>) -> PyResult<Vec<Py<PyAny>>> {
        self.inner
            .images()
            .iter()
            .map(|image| {
                let item = PyDict::new(py);
                // A package held in memory holds its images in memory: they
                // have no path. The path of a file goes as a string, the type
                // of `PackageImage.path`, which a `pathlib.Path` would fail.
                let path = match &image.archive {
                    ImageArchive::File(path) => Some(path.to_string_lossy().into_owned()),
                    _ => None,
                };
                let size = match &image.archive {
                    ImageArchive::Memory(archive) => Some(archive.len() as u64),
                    ImageArchive::File(path) => std::fs::metadata(path).ok().map(|file| file.len()),
                    _ => None,
                };
                item.set_item("path", path)?;
                item.set_item("reference", image.reference.as_deref())?;
                item.set_item("size", size)?;
                Ok(item.into_any().unbind())
            })
            .collect()
    }

    /// The archive of the image at `index` of the package: the bytes held in
    /// memory, or those of its file.
    ///
    /// # Errors
    ///
    /// Raises `IndexError` for an index the package has no image at, and
    /// `HostFileError` when the file cannot be read.
    fn image_archive<'py>(&self, py: Python<'py>, index: usize) -> PyResult<Bound<'py, PyBytes>> {
        let images = self.inner.images();
        let image = images
            .get(index)
            .ok_or_else(|| PyIndexError::new_err(format!("the package has no image {index}")))?;
        match &image.archive {
            ImageArchive::Memory(archive) => Ok(PyBytes::new(py, archive)),
            ImageArchive::File(path) => {
                let archive = std::fs::read(path).map_err(|source| {
                    crate::error::to_py(docker_sandbox::Error::File {
                        path: path.clone(),
                        source,
                    })
                })?;
                Ok(PyBytes::new(py, &archive))
            }
            _ => Err(PyIndexError::new_err(format!(
                "the image {index} of the package is in no archive this version reads"
            ))),
        }
    }

    /// The creation request of a sandbox named `name` from this package.
    fn request(&self, py: Python<'_>, name: String) -> PyResult<Py<PyAny>> {
        let request = self.inner.request(name).map_err(crate::error::to_py)?;
        to_py(py, &request)
    }

    /// Loads the images of the package into the daemon; returns how many.
    fn load_images<'py>(&self, py: Python<'py>, client: &Client) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let client = client.inner.clone();
        serde_future(py, async move { inner.load_images(&client).await })
    }

    /// Loads the images and creates the sandbox `name` from the package.
    fn create<'py>(
        &self,
        py: Python<'py>,
        client: &Client,
        name: String,
    ) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let client = client.inner.clone();
        serde_future(py, async move { inner.create(&client, name).await })
    }

    /// Loads the images and creates a sandbox from a request of the package,
    /// adjusted by the caller.
    fn create_with<'py>(
        &self,
        py: Python<'py>,
        client: &Client,
        request: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let request: CreateRequest = from_py(request)?;
        let inner = self.inner.clone();
        let client = client.inner.clone();
        serde_future(
            py,
            async move { inner.create_with(&client, &request).await },
        )
    }

    /// Installs the kits of the package in place in a running sandbox;
    /// returns how many artifacts were installed.
    fn install_into<'py>(&self, py: Python<'py>, sandbox: &Sandbox) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let sandbox = sandbox.inner.clone();
        serde_future(py, async move { inner.install_into(&sandbox).await })
    }

    /// Adds the kits of the package to a sandbox by swapping its container.
    fn add_to<'py>(&self, py: Python<'py>, sandbox: &Sandbox) -> PyResult<Bound<'py, PyAny>> {
        let inner = self.inner.clone();
        let sandbox = sandbox.inner.clone();
        serde_future(py, async move { inner.add_to(&sandbox).await })
    }

    fn __repr__(&self) -> String {
        let dir = self
            .inner
            .dir()
            .map_or_else(|| "memory".to_owned(), |dir| dir.display().to_string());
        format!("KitPackage(dir={dir:?})")
    }
}

/// The agent a kit describes: its program, run options and network needs.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone)]
pub(crate) struct KitAgent {
    /// The agent of the library.
    pub(crate) inner: LibAgent,
}

#[pymethods]
impl KitAgent {
    /// The agent described by a kit artifact, if it describes one.
    #[staticmethod]
    fn from_artifact(artifact: &Bound<'_, PyAny>) -> PyResult<Option<Self>> {
        let artifact: Value = from_py(artifact)?;
        Ok(LibAgent::from_artifact(&artifact).map(|inner| Self { inner }))
    }

    /// The name of the agent.
    #[getter]
    fn name(&self) -> &str {
        &self.inner.name
    }

    /// The display name of the agent.
    #[getter]
    fn display_name(&self) -> Option<&str> {
        self.inner.display_name.as_deref()
    }

    /// The program of the agent.
    #[getter]
    fn binary(&self) -> Option<&str> {
        self.inner.binary.as_deref()
    }

    /// The options the kit runs the agent with.
    #[getter]
    fn run_options(&self) -> Vec<String> {
        self.inner.run_options.clone()
    }

    /// The network entries the kit declares.
    #[getter]
    fn network(&self) -> Vec<String> {
        self.inner.network.clone()
    }

    /// The command line that runs the agent with `args`.
    fn command(&self, args: Vec<String>) -> Vec<String> {
        self.inner.command(args)
    }

    /// The hosts the agent needs to reach.
    fn hosts(&self) -> Vec<String> {
        self.inner.hosts()
    }

    fn __repr__(&self) -> String {
        format!("KitAgent(name={:?})", self.inner.name)
    }
}
