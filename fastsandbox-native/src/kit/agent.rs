//! The agents `sbx` knows, and their profiles: the keys they take, the
//! variables they read in clear, and how each runs a prompt without a
//! terminal.
//!
//! An agent crosses the boundary as its name, `claude`, read as
//! `docker-sandbox-kit` reads it; the profiles are those of the crate, written
//! once from the documentation of each agent.

use docker_sandbox_kit::{Agent, HeadlessOutput};
use pyo3::prelude::*;

use super::package::KitAgent;
use crate::error::kit_to_py;

/// An API key an agent takes, as it crosses the boundary: the service the
/// kits declare it for, and the variables the agent reads it from, the first
/// one preferred.
type KeyParts = (&'static str, Vec<&'static str>);

/// How an agent runs one prompt, as it crosses the boundary: the command, and
/// what it writes on its standard output, `jsonl` or `text`.
type HeadlessParts = (Vec<String>, &'static str);

/// The agent named `name`.
fn agent(name: &str) -> PyResult<Agent> {
    name.parse().map_err(kit_to_py)
}

/// The names of the agents `sbx` knows, in the order of their names.
#[pyfunction]
pub(crate) fn agents() -> Vec<&'static str> {
    Agent::ALL.iter().map(|agent| agent.name()).collect()
}

/// The API keys the agent `name` takes, by the service of the kits.
///
/// # Errors
///
/// Raises `InvalidKitError` for an agent `sbx` does not know.
#[pyfunction]
pub(crate) fn agent_keys(name: &str) -> PyResult<Vec<KeyParts>> {
    Ok(agent(name)?
        .keys()
        .iter()
        .map(|key| (key.service, key.env.to_vec()))
        .collect())
}

/// The variables the agent `name` reads a key from that `sbx` knows no
/// service for, which go into the sandbox as they are.
///
/// # Errors
///
/// Raises `InvalidKitError` for an agent `sbx` does not know.
#[pyfunction]
pub(crate) fn agent_forwarded_env(name: &str) -> PyResult<Vec<&'static str>> {
    Ok(agent(name)?.forwarded_env().to_vec())
}

/// How the agent `name` runs `prompt` without a terminal, its program and the
/// options of its sessions taken from `kit_agent`, the agent its kit
/// declares; `None` when it has no such run.
///
/// # Errors
///
/// Raises `InvalidKitError` for an agent `sbx` does not know.
#[pyfunction]
pub(crate) fn agent_headless(
    name: &str,
    kit_agent: &KitAgent,
    prompt: &str,
) -> PyResult<Option<HeadlessParts>> {
    Ok(agent(name)?
        .headless(&kit_agent.inner, prompt)
        .map(|headless| {
            let output = match headless.output {
                HeadlessOutput::JsonLines => "jsonl",
                // Text, and an output a newer crate names, read as lines of text.
                _ => "text",
            };
            (headless.command, output)
        }))
}
