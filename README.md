# Main-Boss

Deterministic Macro Agent dispatcher. Main-Boss routes tasks to worker repositories and receives terminal reports.

## Project workspace routing

The manual `workflow_dispatch` form accepts an optional `project_id`.

- Reuse the same opaque `project_id` for multiple tasks that should operate on the same persistent project workspace.
- If omitted, Main-Boss uses the generated task UUID as the project ID, creating a new isolated workspace.
- The selected worker receives the project ID in its repository-dispatch payload and uses it to address the corresponding private Backblaze B2 workspace.
- Main-Boss validates project IDs in worker reports before displaying them.

The future authenticated application/backend must resolve project IDs from the signed-in user's project records. This workflow input is a development/admin path and is not a substitute for user authorization.

See the Sub-Agent-1 repository README for Backblaze B2 bucket and credential setup.
