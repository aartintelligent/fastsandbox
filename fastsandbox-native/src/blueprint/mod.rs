//! `docker-sandbox-blueprint`: a whole sandbox described as data, checked,
//! launched, and owned by a lease.
//!
//! A [`SandboxSpec`] wraps the spec of the crate: every method of the crate
//! that builds a spec is a method here, so that the rules of a spec are those
//! of the crate alone, and its JSON form crosses the boundary as it is
//! (`spec.rs`). The values of the keys of a launch stay on the Rust side
//! (`keys.rs`), and the [`Lease`] a launch returns owns the sandbox until it
//! is shut down or detached (`lease.rs`).

mod keys;
mod lease;
mod spec;

pub(crate) use self::keys::Keys;
pub(crate) use self::lease::Lease;
pub(crate) use self::spec::SandboxSpec;
