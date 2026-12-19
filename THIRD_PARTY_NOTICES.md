# Third-party notices

OpenDive itself is licensed under the GNU General Public License v3.0 only
(`GPL-3.0-only`, see [LICENSE](LICENSE)). The components and notices below are
kept here as required by their own licenses.

## Windows key and pointer mappings

`clients/windows/src/keys.rs` includes code ported from the Windows port in the
`aievolutionpl/Voice-control-agent` fork of OpenDive, file
`src/opendive/act/windows.py` (the virtual-key table, extended keys, the
65536-unit absolute pointer mapping, Unicode typing as UTF-16 units and the
wheel range check).

Source: <https://github.com/aievolutionpl/Voice-control-agent>

License: MIT — <https://github.com/aievolutionpl/Voice-control-agent/blob/main/LICENSE>

The original MIT copyright and permission notice remain in place with that
project and its source history; this file records that the ported code
continues to be distributed under the MIT terms.

## Dexter-1

The optional pointer lane talks to Steelman Labs' Dexter-1 0.8B model and
server, licensed under Apache-2.0. Neither the model nor its server is bundled
in this repository.

## Rust crates

Dependencies of `clients/` are pinned in `clients/Cargo.lock`. They use
permissive licenses (MIT, Apache-2.0 and similar); their notices remain with
the crates.

## Interface fonts

Geist and Geist Mono are used under the SIL Open Font License 1.1:
see [`docs/assets/fonts/LICENSE-geist.txt`](docs/assets/fonts/LICENSE-geist.txt).

## Other dependencies

Python packages are pinned with exact versions and hashes in `pyproject.toml`
and `scripts/brain-lock*.txt`; their licenses remain with the respective
packages.
