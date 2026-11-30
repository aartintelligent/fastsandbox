//! The runtime the awaitables of the extension run on, and the wait for
//! their completions before the interpreter finalizes.
//!
//! Every call of the extension is a future of the crates run on the shared
//! tokio runtime of `pyo3-async-runtimes`, whose result a task of its
//! blocking pool hands to the asyncio event loop (`call_soon_threadsafe`).
//! That call releases the interpreter lock while it wakes the loop: the main
//! thread may then take the result, end `asyncio.run` and start finalizing
//! the interpreter while the blocking task still has to take the lock back.
//! `CPython` before 3.14 terminates a thread that takes the lock during
//! finalization with `pthread_exit`, which unwinds the Rust frames of that
//! task and drops Python objects without the lock, against the collector of
//! the main thread: the process crashes on its way out (SIGSEGV), its work
//! done. `CPython` 3.14 hangs such a thread instead.
//!
//! [`Runtime`] is the tokio runtime of `pyo3-async-runtimes` whose blocking
//! tasks, the completions, are counted; [`wait_for_completions`], registered
//! with `atexit`, which runs before the interpreter finalizes, waits for them
//! with the lock released, so that none is left inside the interpreter.

use std::cell::OnceCell;
use std::future::Future;
use std::pin::Pin;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use pyo3::prelude::*;
use pyo3_async_runtimes::TaskLocals;
use pyo3_async_runtimes::generic::{ContextExt, Runtime as GenericRuntime};

/// How long the interpreter waits for the completions under way when it
/// exits: a completion takes microseconds once it holds the lock again.
const EXIT_WAIT: Duration = Duration::from_secs(2);

/// How often the wait looks at the completions under way.
const EXIT_POLL: Duration = Duration::from_millis(1);

/// The completions under way: blocking tasks scheduled, not yet ended.
static COMPLETING: AtomicUsize = AtomicUsize::new(0);

tokio::task_local! {
    /// The asyncio event loop and context of the task, as
    /// `pyo3-async-runtimes` keeps them for its own tokio runtime.
    static TASK_LOCALS: OnceCell<TaskLocals>;
}

/// A completion under way, counted from its scheduling to its end.
struct Completing;

impl Completing {
    /// Counts a completion.
    fn start() -> Self {
        COMPLETING.fetch_add(1, Ordering::AcqRel);
        Self
    }
}

impl Drop for Completing {
    fn drop(&mut self) {
        COMPLETING.fetch_sub(1, Ordering::AcqRel);
    }
}

/// The tokio runtime of `pyo3-async-runtimes`, its completions counted.
pub(crate) struct Runtime;

impl GenericRuntime for Runtime {
    type JoinError = tokio::task::JoinError;
    type JoinHandle = tokio::task::JoinHandle<()>;

    fn spawn<F>(fut: F) -> Self::JoinHandle
    where
        F: Future<Output = ()> + Send + 'static,
    {
        pyo3_async_runtimes::tokio::get_runtime().spawn(fut)
    }

    fn spawn_blocking<F>(f: F) -> Self::JoinHandle
    where
        F: FnOnce() + Send + 'static,
    {
        // Counted before it is scheduled: the result it hands over cannot
        // reach the event loop before the count says it is under way.
        let completing = Completing::start();
        pyo3_async_runtimes::tokio::get_runtime().spawn_blocking(move || {
            let _completing = completing;
            f();
        })
    }
}

impl ContextExt for Runtime {
    fn scope<F, R>(locals: TaskLocals, fut: F) -> Pin<Box<dyn Future<Output = R> + Send>>
    where
        F: Future<Output = R> + Send + 'static,
    {
        let cell = OnceCell::new();
        // A new cell: setting it cannot fail.
        let _ = cell.set(locals);
        Box::pin(TASK_LOCALS.scope(cell, fut))
    }

    fn get_task_locals() -> Option<TaskLocals> {
        TASK_LOCALS
            .try_with(|cell| cell.get().cloned())
            .unwrap_or_default()
    }
}

/// `fut` as an asyncio awaitable, run on [`Runtime`].
///
/// # Errors
///
/// Fails when no event loop runs, or the awaitable cannot be made.
pub(crate) fn future_into_py<F, T>(py: Python<'_>, fut: F) -> PyResult<Bound<'_, PyAny>>
where
    F: Future<Output = PyResult<T>> + Send + 'static,
    T: for<'py> IntoPyObject<'py> + Send + 'static,
{
    pyo3_async_runtimes::generic::future_into_py::<Runtime, F, T>(py, fut)
}

/// Waits, the interpreter lock released, until no completion is under way,
/// for at most [`EXIT_WAIT`], then closes the bridge of the logs (see
/// [`logging`](crate::logging)): registered with `atexit` when the extension
/// is imported, it runs before the interpreter finalizes.
#[pyfunction]
pub(crate) fn wait_for_completions(py: Python<'_>) {
    py.detach(|| {
        let deadline = Instant::now() + EXIT_WAIT;
        while COMPLETING.load(Ordering::Acquire) > 0 && Instant::now() < deadline {
            std::thread::sleep(EXIT_POLL);
        }
    });
    crate::logging::close(py);
}
