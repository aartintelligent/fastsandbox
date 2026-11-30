//! The logs of the crates, bridged to the `logging` of Python.
//!
//! The crates log through `tracing`. With its `log` feature and no subscriber
//! set, each event is also a record of `log`, which `pyo3-log` hands to the
//! Python logger `fastsandbox.native.<target>`, its `::` read as `.`: e.g.
//! `fastsandbox.native.docker_sandbox.sandbox.collection`. Python decides what
//! shows: under its defaults, warnings and errors only.
//!
//! The level of each logger is read the first time it logs, then cached, so
//! that a record nobody shows costs no call into Python; `reset_logging`,
//! which `connect` calls, reads them again.
//!
//! A record logged from a thread of the runtime takes the interpreter lock,
//! which a thread must not take once the interpreter finalizes (see
//! [`runtime`](crate::runtime)): [`close`], at exit, stops the bridge and
//! waits for the records under way; the records that come after are dropped.

use std::sync::OnceLock;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use log::{LevelFilter, Log, Metadata, Record};
use pyo3::prelude::*;
use pyo3_log::{Caching, Logger, ResetHandle};

/// The logger the records go under, the target of each appended.
const PREFIX: &str = "fastsandbox.native";

/// The most detailed level handed to Python: the crates log nothing finer.
const LEVEL: LevelFilter = LevelFilter::Debug;

/// The target of the warning of `docker-sandbox` about an API version it
/// does not support, which `fastsandbox.connect` gives itself, with the
/// range it supports.
const VERSION_TARGET: &str = "docker_sandbox::client::version";

/// How long the exit waits for the records under way.
const EXIT_WAIT: Duration = Duration::from_secs(2);

/// How often the exit looks at the records under way.
const EXIT_POLL: Duration = Duration::from_millis(1);

/// Whether records still go to Python: until the interpreter exits.
static OPEN: AtomicBool = AtomicBool::new(true);

/// The records under way to Python.
static LOGGING: AtomicUsize = AtomicUsize::new(0);

/// Clears the levels the bridge cached, once it is installed.
static RESET: OnceLock<ResetHandle> = OnceLock::new();

/// A record under way to Python, counted until it is handed over.
struct Logging;

impl Logging {
    /// Counts a record.
    fn start() -> Self {
        LOGGING.fetch_add(1, Ordering::SeqCst);
        Self
    }
}

impl Drop for Logging {
    fn drop(&mut self) {
        LOGGING.fetch_sub(1, Ordering::SeqCst);
    }
}

/// The logger of `pyo3-log`, closed when the interpreter exits.
struct Bridge(Logger);

impl Log for Bridge {
    fn enabled(&self, metadata: &Metadata<'_>) -> bool {
        OPEN.load(Ordering::SeqCst) && self.0.enabled(metadata)
    }

    fn log(&self, record: &Record<'_>) {
        // Counted before the check: the exit either sees it under way, or it
        // sees the bridge closed.
        let _logging = Logging::start();
        if OPEN.load(Ordering::SeqCst) {
            self.0.log(record);
        }
    }

    fn flush(&self) {}
}

/// Installs the bridge, when the extension is imported.
///
/// # Errors
///
/// Fails when the `logging` module of Python cannot be imported.
pub(crate) fn install(py: Python<'_>) -> PyResult<()> {
    let logger = Logger::new(py, Caching::LoggersAndLevels)?
        .set_prefix(PREFIX)
        .filter(LEVEL)
        .filter_target(VERSION_TARGET.to_owned(), LevelFilter::Off);
    let reset = logger.reset_handle();
    // The extension is initialized once per process: no other logger of its
    // own `log` can be in place, and one there would keep its records.
    if log::set_boxed_logger(Box::new(Bridge(logger))).is_ok() {
        log::set_max_level(LEVEL);
        // Set once, here: setting it cannot fail.
        let _ = RESET.set(reset);
    }
    Ok(())
}

/// Reads the levels of the Python loggers again, the next time each logs:
/// those set after a record was logged apply from then on.
#[pyfunction]
pub(crate) fn reset_logging() {
    if let Some(reset) = RESET.get() {
        reset.reset();
    }
}

/// Stops handing records to Python, then waits, the interpreter lock
/// released, for those under way, for at most [`EXIT_WAIT`].
pub(crate) fn close(py: Python<'_>) {
    OPEN.store(false, Ordering::SeqCst);
    py.detach(|| {
        let deadline = Instant::now() + EXIT_WAIT;
        while LOGGING.load(Ordering::SeqCst) > 0 && Instant::now() < deadline {
            std::thread::sleep(EXIT_POLL);
        }
    });
}
