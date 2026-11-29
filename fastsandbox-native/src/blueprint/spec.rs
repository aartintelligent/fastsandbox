//! The spec of a sandbox: built as the crate builds it, read from and written
//! to its JSON form, checked, and launched.

use std::path::PathBuf;

use docker_sandbox::sandbox::Workspace;
use docker_sandbox_blueprint::KeySpec;
use docker_sandbox_kit::Agent;
use pyo3::prelude::*;
use pyo3::types::PyType;

use super::keys::Keys;
use super::lease::Lease;
use crate::client::Client;
use crate::convert::{from_py, to_py};
use crate::error::{blueprint_to_py, kit_to_py};
use crate::kit::{KitCache, KitPackage, mcp_server_of, written};

/// A whole sandbox described as data: everything it receives but its name and
/// the values of its keys.
#[pyclass(frozen, eq, module = "fastsandbox._native")]
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct SandboxSpec {
    /// The spec of the crate.
    pub(super) inner: docker_sandbox_blueprint::SandboxSpec,
}

impl SandboxSpec {
    /// The spec, changed by `change`.
    fn with(
        &self,
        change: impl FnOnce(
            docker_sandbox_blueprint::SandboxSpec,
        ) -> docker_sandbox_blueprint::SandboxSpec,
    ) -> Self {
        Self {
            inner: change(self.inner.clone()),
        }
    }
}

#[pymethods]
impl SandboxSpec {
    /// A spec that names no base kit, for a launch on a package the program
    /// holds (`launch_package`); `check` and `launch` refuse it.
    #[new]
    fn new() -> Self {
        Self {
            inner: docker_sandbox_blueprint::SandboxSpec::default(),
        }
    }

    /// A sandbox of the kit of the agent `agent`, resolved as `sbx create
    /// <agent>` resolves it.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for an agent `sbx` does not know.
    #[staticmethod]
    fn agent(agent: &str) -> PyResult<Self> {
        let agent: Agent = agent.parse().map_err(kit_to_py)?;
        Ok(Self {
            inner: docker_sandbox_blueprint::SandboxSpec::agent(agent),
        })
    }

    /// A sandbox of the published kit `reference`.
    #[staticmethod]
    fn base(reference: String) -> Self {
        Self {
            inner: docker_sandbox_blueprint::SandboxSpec::base(reference),
        }
    }

    /// A sandbox of the kit package of the directory `dir`.
    #[staticmethod]
    fn package(dir: PathBuf) -> Self {
        Self {
            inner: docker_sandbox_blueprint::SandboxSpec::package(dir),
        }
    }

    /// The spec of the JSON form `form`; an unknown field is refused.
    ///
    /// # Errors
    ///
    /// Raises `InvalidSpecError` for a form that is not one of a spec.
    #[classmethod]
    fn from_json(_class: &Bound<'_, PyType>, form: &Bound<'_, PyAny>) -> PyResult<Self> {
        let form: serde_json::Value = from_py(form)?;
        serde_json::from_value(form)
            .map(|inner| Self { inner })
            .map_err(|error| {
                blueprint_to_py(docker_sandbox_blueprint::Error::InvalidSpec(format!(
                    "not the JSON form of a spec: {error}"
                )))
            })
    }

    /// The JSON form of the spec.
    fn to_json(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        to_py(py, &self.inner)
    }

    /// Gives the value `value` to the argument `name` of the base kit.
    fn with_arg(&self, name: String, value: String) -> Self {
        self.with(|spec| spec.with_arg(name, value))
    }

    /// Composes the mixin of the JSON form `form`.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for a mixin the crate refuses.
    fn with_mixin(&self, form: &Bound<'_, PyAny>) -> PyResult<Self> {
        let mixin = written(form)?;
        Ok(self.with(|spec| spec.with_mixin(mixin)))
    }

    /// Composes the mixin of the directory `dir`, read when the spec is
    /// checked or launched.
    fn with_mixin_dir(&self, dir: PathBuf) -> Self {
        self.with(|spec| spec.with_mixin_dir(dir))
    }

    /// Bind-mounts the host directory `dir` as the workspace.
    fn with_workspace(&self, dir: String) -> Self {
        self.with(|spec| spec.with_workspace(dir))
    }

    /// Runs the agent on a private clone of the Git repository at
    /// `repository`.
    fn with_cloned_workspace(&self, repository: String) -> Self {
        self.with(|spec| spec.with_cloned_workspace(repository))
    }

    /// Bind-mounts a further host directory or file, `mount` in the serde
    /// form of `Workspace`.
    fn with_mount(&self, mount: &Bound<'_, PyAny>) -> PyResult<Self> {
        let mount: Workspace = from_py(mount)?;
        Ok(self.with(|spec| spec.with_mount(mount)))
    }

    /// Allows `hosts`, host patterns.
    fn with_network_allow(&self, hosts: Vec<String>) -> Self {
        self.with(|spec| spec.with_network_allow(hosts))
    }

    /// Refuses `hosts`, host patterns, whatever else allows them.
    fn with_network_deny(&self, hosts: Vec<String>) -> Self {
        self.with(|spec| spec.with_network_deny(hosts))
    }

    /// Allows the HTTP requests of `methods` to `path` on `hosts`, once the
    /// sandbox runs.
    fn with_http_allow(&self, hosts: Vec<String>, methods: Vec<String>, path: String) -> Self {
        self.with(|spec| spec.with_http_allow(hosts, methods, path))
    }

    /// Refuses the HTTP requests of `methods` to `path` on `hosts`, once the
    /// sandbox runs.
    fn with_http_deny(&self, hosts: Vec<String>, methods: Vec<String>, path: String) -> Self {
        self.with(|spec| spec.with_http_deny(hosts, methods, path))
    }

    /// Gives the sandbox the API key of the JSON form `form`, whose value
    /// comes at launch.
    ///
    /// # Errors
    ///
    /// Raises `InvalidSpecError` for a form that is not one of a key.
    fn with_key(&self, form: &Bound<'_, PyAny>) -> PyResult<Self> {
        let form: serde_json::Value = from_py(form)?;
        let key: KeySpec = serde_json::from_value(form).map_err(|error| {
            blueprint_to_py(docker_sandbox_blueprint::Error::InvalidSpec(format!(
                "keys: {error}"
            )))
        })?;
        Ok(self.with(|spec| spec.with_key(key)))
    }

    /// Gives the sandbox every API key its agent takes, as its profile says,
    /// each optional.
    fn with_agent_keys(&self) -> Self {
        self.with(docker_sandbox_blueprint::SandboxSpec::with_agent_keys)
    }

    /// Gives the sandbox every API key `agent` takes, as its profile says,
    /// each optional, whatever the base kit of the spec.
    ///
    /// # Errors
    ///
    /// Raises `InvalidKitError` for an agent `sbx` does not know.
    fn with_keys_of(&self, agent: &str) -> PyResult<Self> {
        let agent: Agent = agent.parse().map_err(kit_to_py)?;
        Ok(self.with(|spec| spec.with_keys_of(agent)))
    }

    /// Registers in the agent the MCP server `description`.
    ///
    /// # Errors
    ///
    /// Raises `ValueError` for a description that names no server.
    fn with_mcp(&self, description: &Bound<'_, PyAny>) -> PyResult<Self> {
        let server = mcp_server_of(description)?;
        Ok(self.with(|spec| spec.with_mcp(server)))
    }

    /// Sets the variable `key` of the sandbox to `value`, in clear.
    fn with_env(&self, key: String, value: String) -> Self {
        self.with(|spec| spec.with_env(key, value))
    }

    /// Sets the number of virtual CPUs.
    fn with_cpus(&self, cpus: u32) -> Self {
        self.with(|spec| spec.with_cpus(cpus))
    }

    /// Sets the memory limit, in the notation of `sbx` (`4g`).
    fn with_memory(&self, memory: String) -> Self {
        self.with(|spec| spec.with_memory(memory))
    }

    /// Keeps the sandbox when a launch fails after its creation.
    fn keep_on_failure(&self) -> Self {
        self.with(docker_sandbox_blueprint::SandboxSpec::keep_on_failure)
    }

    /// Checks the spec against the rules of a launch and the kit policy of
    /// the daemon of `client`, without pulling or writing anything.
    fn check<'py>(&self, py: Python<'py>, client: &Client) -> PyResult<Bound<'py, PyAny>> {
        let spec = self.inner.clone();
        let client = client.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            spec.check(&client).await.map_err(blueprint_to_py)
        })
    }

    /// Checks that `keys` gives a value to every key of the spec that is not
    /// optional, and to no other variable.
    ///
    /// # Errors
    ///
    /// Raises `InvalidSpecError` when it does not.
    fn check_keys(&self, keys: &Keys) -> PyResult<()> {
        self.inner.check_keys(&keys.inner).map_err(blueprint_to_py)
    }

    /// Launches the sandbox `name` from the spec, its keys given `keys`, its
    /// kit taken from `cache` when given, and resolves to the lease that owns
    /// it.
    #[pyo3(signature = (client, name, keys, cache=None))]
    fn launch<'py>(
        &self,
        py: Python<'py>,
        client: &Client,
        name: String,
        keys: &Keys,
        cache: Option<&KitCache>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let spec = self.inner.clone();
        let client = client.inner.clone();
        let keys = keys.inner.clone();
        let cache = cache.map(|cache| cache.inner.clone());
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            let lease = match &cache {
                Some(cache) => spec.launch_with(&client, name, &keys, cache).await,
                None => spec.launch(&client, name, &keys).await,
            };
            lease.map(Lease::new).map_err(blueprint_to_py)
        })
    }

    /// Launches the sandbox `name` from the spec, its keys given `keys`, its
    /// base kit the package `package`, held in memory or not; the spec names
    /// no base kit.
    ///
    /// # Errors
    ///
    /// Raises the error classes of the blueprint, `InvalidSpecError` among
    /// them when the spec names a base kit of its own.
    fn launch_package<'py>(
        &self,
        py: Python<'py>,
        client: &Client,
        name: String,
        keys: &Keys,
        package: &KitPackage,
    ) -> PyResult<Bound<'py, PyAny>> {
        let spec = self.inner.clone();
        let client = client.inner.clone();
        let keys = keys.inner.clone();
        let package = package.inner.clone();
        pyo3_async_runtimes::tokio::future_into_py(py, async move {
            spec.launch_package(&client, name, &keys, &package)
                .await
                .map(Lease::new)
                .map_err(blueprint_to_py)
        })
    }

    fn __repr__(&self) -> String {
        format!(
            "SandboxSpec({})",
            serde_json::to_string(&self.inner).unwrap_or_default()
        )
    }
}
