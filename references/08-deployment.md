# Deployment

- Confirm deployment is explicitly included in the contract and the exact target/action is approved.
- Verify the target and use the least-privileged deployment path; never expose credentials.
- Policy-check every command. The shell policy blocks shell-based downloads, hidden or inline script execution, and out-of-workspace paths.
- Deploy, verify the resulting target, and record the outcome. Stop on policy blocks, unexpected prompts, or caps.
- Report what was deployed, where, verification results, and rollback/recovery information.
