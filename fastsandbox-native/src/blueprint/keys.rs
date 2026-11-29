//! The values of the API keys of a launch, by the variable of their key.
//!
//! The values are secrets of the crate: Python gives them, and reads back the
//! variables that have one, never a value.

use std::collections::BTreeMap;

use pyo3::prelude::*;

use super::spec::SandboxSpec;

/// The values of the API keys of a launch, by variable.
#[pyclass(frozen, module = "fastsandbox._native")]
#[derive(Debug, Clone, Default)]
pub(crate) struct Keys {
    /// The values of the crate.
    pub(super) inner: docker_sandbox_blueprint::Keys,
}

#[pymethods]
impl Keys {
    /// The values `values`, by variable.
    #[new]
    #[pyo3(signature = (values=BTreeMap::new()))]
    fn new(values: BTreeMap<String, String>) -> Self {
        Self {
            inner: values.into_iter().collect(),
        }
    }

    /// The values the environment of the process holds for the keys of
    /// `spec`, each read from the variable of its key; a variable unset or
    /// empty gives no value, which an optional key does without.
    #[staticmethod]
    fn from_env(spec: &SandboxSpec) -> Self {
        Self {
            inner: docker_sandbox_blueprint::Keys::from_env(&spec.inner),
        }
    }

    /// The values, with `value` given to the key read from the variable
    /// `env`.
    fn with_key(&self, env: String, value: String) -> Self {
        Self {
            inner: self.inner.clone().with_key(env, value),
        }
    }

    /// The variables given a value.
    #[getter]
    fn envs(&self) -> Vec<String> {
        self.inner.envs().map(str::to_owned).collect()
    }

    fn __repr__(&self) -> String {
        format!("Keys(envs={:?})", self.envs())
    }
}
