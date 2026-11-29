//! Errors of the crates of `docker-sandbox` as the exceptions of
//! `fastsandbox.exceptions`.
//!
//! The exception classes are Python, so that they carry typed attributes and
//! documentation and can be caught without importing the extension: this
//! module only classifies an error and calls the matching class with its
//! message and its details as keyword arguments. Every class derives from
//! `fastsandbox.exceptions.SandboxError`.

use docker_sandbox::Error;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

/// The Python module that defines the exception hierarchy.
const ERRORS_MODULE: &str = "fastsandbox.exceptions";

/// Converts an error of the library into the matching Python exception.
///
/// Attaches to the interpreter on its own, so that it can be called from a
/// future running on the tokio runtime.
#[allow(
    clippy::needless_pass_by_value,
    reason = "the signature of the `map_err` callbacks it is used as"
)]
pub(crate) fn to_py(err: Error) -> PyErr {
    Python::attach(|py| build(py, &err).unwrap_or_else(|failure| failure))
}

/// Converts a host a network rule cannot name into
/// `InvalidHostPatternError`, with the text given and why it names no host.
#[allow(
    clippy::needless_pass_by_value,
    reason = "the signature of the `map_err` callbacks it is used as"
)]
pub(crate) fn host_pattern_to_py(err: docker_sandbox::policy::InvalidHostPattern) -> PyErr {
    Python::attach(|py| {
        let details = PyDict::new(py);
        let instance = details
            .set_item("pattern", &err.pattern)
            .and_then(|()| details.set_item("reason", err.reason))
            .and_then(|()| py.import(ERRORS_MODULE))
            .and_then(|module| module.getattr("InvalidHostPatternError"))
            .and_then(|class| class.call((err.to_string(),), Some(&details)));
        instance.map_or_else(|failure| failure, PyErr::from_value)
    })
}

/// Converts an error of `docker-sandbox-kit` into the matching Python
/// exception: an error of the client as [`to_py`] does, a failed compilation
/// as `KitCompileError`, a refused kit as `InvalidKitError` and a refused
/// forging as `KitForgeError`.
#[allow(
    clippy::needless_pass_by_value,
    reason = "the signature of the `map_err` callbacks it is used as"
)]
pub(crate) fn kit_to_py(err: docker_sandbox_kit::Error) -> PyErr {
    if let docker_sandbox_kit::Error::Client(client) = err {
        return to_py(client);
    }
    Python::attach(|py| build_kit(py, &err).unwrap_or_else(|failure| failure))
}

/// Converts an error of `docker-sandbox-blueprint` into the matching Python
/// exception: an error of the client or of the kits as [`to_py`] and
/// [`kit_to_py`] do, a spec that breaks a rule of a launch as
/// `InvalidSpecError`, and a launch that failed once its sandbox existed as
/// `LaunchError`, the error of the client as its cause.
#[allow(
    clippy::needless_pass_by_value,
    reason = "the signature of the `map_err` callbacks it is used as"
)]
pub(crate) fn blueprint_to_py(err: docker_sandbox_blueprint::Error) -> PyErr {
    match err {
        docker_sandbox_blueprint::Error::Client(client) => to_py(client),
        docker_sandbox_blueprint::Error::Kit(kit) => kit_to_py(kit),
        other => Python::attach(|py| build_blueprint(py, &other).unwrap_or_else(|failure| failure)),
    }
}

/// Builds the exception of `err`, an error of `docker-sandbox-blueprint` of
/// its own, or the error met while building it.
fn build_blueprint(py: Python<'_>, err: &docker_sandbox_blueprint::Error) -> PyResult<PyErr> {
    let details = PyDict::new(py);
    let mut cause = None;
    let class = match err {
        docker_sandbox_blueprint::Error::InvalidSpec(_) => "InvalidSpecError",
        docker_sandbox_blueprint::Error::Launch {
            sandbox,
            id,
            step,
            kept,
            source,
            ..
        } => {
            details.set_item("sandbox", sandbox)?;
            details.set_item("id", id)?;
            details.set_item("step", launch_step(*step))?;
            details.set_item("kept", kept)?;
            details.set_item("transient", source.is_transient())?;
            cause = Some(build(py, source).unwrap_or_else(|failure| failure));
            "LaunchError"
        }
        // A variant added by a newer `docker-sandbox-blueprint`: still a
        // SandboxError.
        _ => "SandboxError",
    };
    let module = py.import(ERRORS_MODULE)?;
    let instance = module
        .getattr(class)?
        .call((err.to_string(),), Some(&details))?;
    let error = PyErr::from_value(instance);
    error.set_cause(py, cause);
    Ok(error)
}

/// The name of the step of a launch, as `LaunchError.step` holds it.
fn launch_step(step: docker_sandbox_blueprint::LaunchStep) -> &'static str {
    match step {
        docker_sandbox_blueprint::LaunchStep::Start => "start",
        docker_sandbox_blueprint::LaunchStep::Network => "network",
        docker_sandbox_blueprint::LaunchStep::Keys => "keys",
        // A step added by a newer `docker-sandbox-blueprint`.
        _ => "unknown",
    }
}

/// Builds the exception of `err`, an error of `docker-sandbox-kit` that is
/// not one of the client, or the error met while building it.
fn build_kit(py: Python<'_>, err: &docker_sandbox_kit::Error) -> PyResult<PyErr> {
    let details = PyDict::new(py);
    details.set_item("transient", err.is_transient())?;
    let class = match err {
        docker_sandbox_kit::Error::Compile(_) => "KitCompileError",
        docker_sandbox_kit::Error::InvalidKit { kit, message } => {
            details.set_item("kit", kit)?;
            details.set_item("reason", message)?;
            "InvalidKitError"
        }
        docker_sandbox_kit::Error::Forge(_) => "KitForgeError",
        // A variant added by a newer `docker-sandbox-kit`: still a
        // SandboxError.
        _ => "SandboxError",
    };
    let module = py.import(ERRORS_MODULE)?;
    let instance = module
        .getattr(class)?
        .call((err.to_string(),), Some(&details))?;
    Ok(PyErr::from_value(instance))
}

/// Builds the exception of `err`, or the error met while building it.
fn build(py: Python<'_>, err: &Error) -> PyResult<PyErr> {
    let details = PyDict::new(py);
    details.set_item("transient", err.is_transient())?;
    let class = classify(err, &details)?;
    let module = py.import(ERRORS_MODULE)?;
    let instance = module
        .getattr(class)?
        .call((err.to_string(),), Some(&details))?;
    Ok(PyErr::from_value(instance))
}

/// The class name for `err`, with its details added to `details`.
fn classify(err: &Error, details: &Bound<'_, PyDict>) -> PyResult<&'static str> {
    let class = match err {
        Error::Api(api) => {
            details.set_item("operation", api.operation())?;
            details.set_item("status", api.status().as_u16())?;
            details.set_item("code", api.code())?;
            details.set_item("detail", api.message())?;
            if err.is_not_found() {
                "NotFoundError"
            } else if err.is_conflict() {
                "ConflictError"
            } else if err.is_invalid_input() {
                "InvalidInputError"
            } else {
                "ApiError"
            }
        }
        Error::Connect { path, .. } => {
            details.set_item("path", path.to_string_lossy())?;
            "DaemonUnavailableError"
        }
        Error::Http { operation, .. } => {
            details.set_item("operation", *operation)?;
            "DaemonUnavailableError"
        }
        Error::NoSocketPath | Error::Connection(_) => "DaemonUnavailableError",
        Error::Timeout { operation, after } => {
            details.set_item("operation", *operation)?;
            details.set_item("after", after.as_secs_f64())?;
            "SandboxTimeoutError"
        }
        Error::Failed { operation, .. } => {
            details.set_item("operation", *operation)?;
            "OperationFailedError"
        }
        Error::Decode { operation, .. } => {
            details.set_item("operation", *operation)?;
            "ProtocolError"
        }
        Error::UnsupportedVersion { found, supported } => {
            details.set_item("found", found)?;
            details.set_item("supported", supported)?;
            "UnsupportedVersionError"
        }
        Error::InvalidRequest(_) => "InvalidRequestError",
        Error::File { path, .. } => {
            details.set_item("path", path.to_string_lossy())?;
            "HostFileError"
        }
        Error::Archive { operation, .. } => {
            details.set_item("operation", *operation)?;
            "ArchiveError"
        }
        Error::CommandFailed(output) => {
            details.set_item("exit_code", output.exit_code)?;
            details.set_item("stdout", &output.stdout)?;
            details.set_item("stderr", &output.stderr)?;
            "CommandFailedError"
        }
        Error::Package { path, .. } => {
            details.set_item("path", path.to_string_lossy())?;
            "KitPackageError"
        }
        // A variant added by a newer `docker-sandbox`: still a SandboxError.
        _ => "SandboxError",
    };
    Ok(class)
}

/// The error of a stream or session used after it was closed.
pub(crate) fn closed(what: &str) -> PyErr {
    PyRuntimeError::new_err(format!("the {what} is closed"))
}
