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
//!
//! The crates also run tasks of their own to their end, whatever their
//! callers do: a creation, a launch, a kit compilation or the removal of a
//! lease given up on the way finishes and removes what it made. The runtime
//! ends with the process, and those tasks with it: every client the
//! extension builds counts them in one [`Background`], which the exit waits
//! for first, for at most [`CLEANUP_WAIT`].

use std::cell::OnceCell;
use std::future::Future;
use std::pin::Pin;
use std::sync::LazyLock;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use docker_sandbox::Background;
use pyo3::prelude::*;
use pyo3_async_runtimes::TaskLocals;
use pyo3_async_runtimes::generic::{ContextExt, Runtime as GenericRuntime};

/// How long the interpreter waits for the completions under way when it
/// exits: a completion takes microseconds once it holds the lock again.
const EXIT_WAIT: Duration = Duration::from_secs(2);

/// How often the wait looks at the completions under way.
const EXIT_POLL: Duration = Duration::from_millis(1);

/// How long the interpreter waits, as it exits, for the tasks the crates run
/// to their end: a deletion takes about a second, a creation or a kit
/// compilation given up can take minutes.
const CLEANUP_WAIT: Duration = Duration::from_secs(10);

/// How long each slice of the wait for those tasks lasts, between which a
/// second Ctrl-C gives the wait up.
const CLEANUP_SLICE: Duration = Duration::from_millis(50);

/// The tasks the crates run to their end, for every client of the process.
static BACKGROUND: LazyLock<Background> = LazyLock::new(Background::new);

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

/// The [`Background`] every client of the extension counts its tasks in.
pub(crate) fn background() -> Background {
    BACKGROUND.clone()
}

/// Waits, the interpreter lock released, for the tasks the crates run to
/// their end, for at most [`CLEANUP_WAIT`] or until a second Ctrl-C, and
/// warns of those cut short; then until no completion is under way, for at
/// most [`EXIT_WAIT`]; then closes the bridge of the logs (see
/// [`logging`](crate::logging)), which the cleanups may still log through.
/// Registered with `atexit` when the extension is imported, it runs before
/// the interpreter finalizes.
#[pyfunction]
pub(crate) fn wait_for_completions(py: Python<'_>) {
    wait_for_cleanups(py);
    py.detach(|| {
        let deadline = Instant::now() + EXIT_WAIT;
        while COMPLETING.load(Ordering::Acquire) > 0 && Instant::now() < deadline {
            std::thread::sleep(EXIT_POLL);
        }
    });
    crate::logging::close(py);
}

/// Waits for the tasks of [`BACKGROUND`], in slices of [`CLEANUP_SLICE`]
/// between which the signals of Python are handled, and warns on the
/// `fastsandbox` logger of those still under way at the end.
fn wait_for_cleanups(py: Python<'_>) {
    let runtime = pyo3_async_runtimes::tokio::get_runtime();
    let deadline = Instant::now() + CLEANUP_WAIT;
    while BACKGROUND.pending() > 0 && Instant::now() < deadline {
        py.detach(|| {
            // Made within the runtime, whose timers it needs; a slice that
            // expires is the next turn of the loop.
            let _ = runtime
                .block_on(async { tokio::time::timeout(CLEANUP_SLICE, BACKGROUND.wait()).await });
        });
        // A second Ctrl-C gives the wait up: the program is to end now.
        if py.check_signals().is_err() {
            break;
        }
    }
    let left = BACKGROUND.pending();
    if left > 0 {
        let warned =
            py.import("logging").and_then(|logging| {
                logging.call_method1("getLogger", ("fastsandbox",))?.call_method1(
                "warning",
                (
                    "%s cleanups of sandboxes given up were cut short by the exit: what they \
                     were removing may stay (sbx ls, sbx policy ls)",
                    left,
                ),
            )
            });
        // A logging that fails as the interpreter exits has nothing to say.
        drop(warned);
    }
}
