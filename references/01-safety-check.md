# Safety check

- Restate the requested outcome, deliverables, and explicit exclusions.
- Resolve the workspace root and ensure reads/writes stay within it.
- Identify external side effects, sensitive data, credentials, and untrusted inputs.
- Define action-level approvals and stop conditions, including time, token, and iteration caps.
- Reject or narrow unsafe or out-of-scope work; policy blocks cannot be overridden by approval.
- Record the starting stage and any required approvals in the local audit trail.
