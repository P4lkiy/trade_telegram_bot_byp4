# Security Policy

## Scope

This repository contains a Telegram commerce platform for local development
and portfolio demonstration. Do not use the published code or configuration as
a production deployment without completing the security and operations
checklist in the README and `docs/`.

## Reporting a vulnerability

Please do not open a public issue for a vulnerability. Report it privately to
the repository owner through GitHub's private vulnerability reporting feature,
or use the private contact channel configured by the owner.

Include:

- affected service and file or endpoint;
- steps to reproduce in a local environment;
- security impact and realistic attack scenario;
- suggested mitigation, if known.

Do not include real Telegram tokens, R2 credentials, database passwords,
personal data, or production URLs in a report.

## Secret handling

- `.env` files are ignored and must never be committed.
- `.env.example` contains placeholders only.
- CI uses isolated fake credentials and temporary databases.
- Rotate any credential immediately if it is accidentally exposed.
