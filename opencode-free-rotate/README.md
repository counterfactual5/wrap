# OpenCode Free Rotate — release preparation

**Not released. Do not install this snapshot.** This directory is being prepared
as a standalone OpenCode V2 plugin. The copied `index.js` is a development
baseline, not an audited or packaged release.

## Intended use

The goal is an opt-in virtual model that selects eligible free OpenCode models,
keeps a session on a selected model, and handles provider limits. It is not an
OpenCode Go subscription router. Exact behavior must be verified before release.

## Local directory install verified

This directory can be installed locally by placing its `src/` alongside an
OpenCode V2 CLI and using the OpenCode CLI with an isolated `HOME` and
`XDG_CONFIG_HOME`/`XDG_STATE_HOME`. No real user configuration, credentials,
or inference is used or touched. Verification is done with `node --test
test/install.test.mjs` in an isolated temporary directory.

## Distribution (Git / npm)

A one-command `npm install` or Git distribution is **NOT** published or verified.
This snapshot is for local development and testing only. Distributing via `npm`
or Git does not constitute a released package; it has not been through the
necessary verification steps, and no claim of suitability for production use is
made.

## Installation and removal

Installation with an isolated OpenCode environment:

```bash
# Pack the plugin (creates opencode-free-rotate-dev-0.0.0-private.tgz)
npm pack --dry-run

# The packed tarball only contains the source files listed in package.json
# (files array): src/, README.md, SECURITY.md, LICENSE.
# Install the packed plugin into your OpenCode V2 environment with an
# isolated HOME and XDG_CONFIG_HOME/XDG_STATE_HOME:
opencode plugin add ./opencode-free-rotate-dev-0.0.0-private.tgz

# Remove the plugin
opencode plugin remove ./opencode-free-rotate-dev-0.0.0-private.tgz
```

Installation, virtual model registration, selection through `/models`,
and removal must be tested with an isolated OpenCode environment before
publication. Existing default models and configuration must not be changed without
user consent.

The packed tarball `opencode-free-rotate-dev-0.0.0-private.tgz` only contains
the source files listed in `package.json` (`files` array): `src/`, `README.md`,
`SECURITY.md`, `LICENSE`. Running `npm pack --dry-run` verifies the contents
only include these safe files.

## Privacy and costs

Free models have different provider data policies; prompts and project contents
may be retained or used for improvement. A failover may send the conversation to
another model provider. Verify provider terms before sending sensitive content.

Catalog pricing may be stale or incorrect and cannot guarantee a zero bill.
See [SECURITY.md](SECURITY.md).

## Development

No verified installable package or complete test suite is present yet. Release
check: `node test/release-check.mjs`. Passing that check only checks documentation
and must not be interpreted as a functional or security validation.