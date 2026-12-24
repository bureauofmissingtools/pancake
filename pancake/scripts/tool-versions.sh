#!/usr/bin/env bash
# Exact tool versions shared by bootstrap and CI.
PANCAKE_NIGHTLY=nightly-2026-11-15
PANCAKE_RUST_TOOLS=(
    cargo-nextest@0.9.154
    cargo-llvm-cov@0.9.4
    cargo-deny@0.22.3
    cargo-mutants@27.1.0
    cargo-hack@0.6.48
    cargo-machete@0.10.1
)
PANCAKE_ACTIONLINT_VERSION=1.7.12
PANCAKE_SHELLCHECK_VERSION=0.12.0
PANCAKE_WASM_BINDGEN_VERSION=0.2.130
