# Security policy

## Reporting a vulnerability

Report it privately through GitHub: on this repository's **Security** tab, choose
**Report a vulnerability**. Please don't open a public issue for a security problem.

## Scope

Powerhouse is a personal edition run by one owner on their own Mac or Windows PC. In
scope:

- the `phd` service and the `ph` CLI (`phd/`), including `ph install` and the secrets
  it holds in the System keychain (Mac) or DPAPI (Windows)
- the core (`core/`) and its loopback API
- the desktop app (`app/`) and its bridge to the core
- the setup and packaging scripts (`ci/`, `scripts/`)

Powerhouse never places orders and holds no broker credentials, so there is no order
path to report against. A way to make it reach an order host, or any host outside its
allowed lists, is in scope.

## Supported versions

| Version | Supported |
| --- | --- |
| 1.0.x | yes |
| earlier | no |
