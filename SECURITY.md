# Security Policy

## Model

LocalTokens is designed for a **trusted local network**. Understand the
boundaries before deploying it anywhere else:

- **Transport**: node traffic is plain HTTP on your LAN. File contents
  sent to remote nodes are not encrypted in transit. Do not point it at
  nodes across untrusted networks.
- **Path guardrail, not a sandbox**: the server refuses to read paths
  under `.ssh`, `.gnupg`, `.aws`, `.kube` and filenames matching
  key/credential/env patterns. This protects against *accidents*, not
  against a malicious client — the MCP client is assumed trusted.
- **Read-only**: LocalTokens never writes to your files. Its only writes
  are its own savings ledger.
- **Prompt injection**: contents of processed files reach local models
  verbatim. Treat local output as untrusted volume — the supervising
  agent must review it (this is also stated in the skill).
- **No telemetry**: nothing leaves your network. Ever.

## Reporting a vulnerability

Open a GitHub issue with the `security` label, or email the maintainer
if disclosure would put users at risk. Reports are welcome and
acknowledged within a week.

## Supported versions

Only the latest minor release receives fixes.
