//! Kit packages, the agent they describe, and the kits of
//! `docker-sandbox-kit`.
//!
//! A kit package is what `sbx create` would send for a kit, replayed through
//! the socket alone (`package.rs`). The forge writes it without the `sbx` CLI,
//! the base kit rebuilt from its published image, in memory or into a
//! directory (`forge.rs`); the compiler captures it once from the CLI, run
//! behind a capturing proxy (`compiler.rs`). The mixins written in Python, and
//! those the crate builds for MCP servers, cross the boundary in `mixin.rs`.

mod compiler;
mod forge;
mod mixin;
mod package;

pub(crate) use self::compiler::KitCompiler;
pub(crate) use self::forge::KitForge;
pub(crate) use self::mixin::{
    check_mixin, mcp_host_server, mcp_mixin, parse_descriptor, read_mixin,
};
pub(crate) use self::package::{KitAgent, KitPackage};
