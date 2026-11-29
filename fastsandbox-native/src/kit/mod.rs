//! Kit packages, the agent they describe, and the kits of
//! `docker-sandbox-kit`.
//!
//! A kit package is what `sbx create` would send for a kit, replayed through
//! the socket alone (`package.rs`). The forge writes it without the `sbx` CLI,
//! the base kit rebuilt from its published image, in memory or into a
//! directory (`forge.rs`); the compiler captures it once from the CLI, run
//! behind a capturing proxy (`compiler.rs`); the cache keeps the package of a
//! composition while it suits the daemon (`cache.rs`). The mixins written in
//! Python, and those the crate builds for MCP servers, cross the boundary in
//! `mixin.rs`; the agents `sbx` knows and their profiles in `agent.rs`.

mod agent;
mod cache;
mod compiler;
mod forge;
mod mixin;
mod package;

pub(crate) use self::agent::{agent_forwarded_env, agent_headless, agent_keys, agents};
pub(crate) use self::cache::KitCache;
pub(crate) use self::compiler::{CompileJob, KitCompiler};
pub(crate) use self::forge::KitForge;
pub(crate) use self::mixin::{
    check_mixin, kit_base, kit_ref, mcp_mixin, mcp_server, mcp_server_form, mcp_server_of,
    mixin_from_ref, parse_descriptor, read_mixin, save_mixin, written,
};
pub(crate) use self::package::{KitAgent, KitPackage};
