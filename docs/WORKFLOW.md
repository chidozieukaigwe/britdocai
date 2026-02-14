Developer workflow for feature branches and sprints

Commit policy

- At the end of each logical chunk of work (a contained change that adds or modifies related files), create a single git commit.
  - A chunk may be: a feature implementation, a set of related tests, a docs update, or a refactor that touches several files.
  - The goal is to keep each commit small and cohesive so it is easy to review and revert if needed.
- Before starting a new chunk, run `git status` to ensure the working tree is clean.
- After completing the chunk, run the project's test-suite (at minimum `make test-unit`). If tests pass, stage changes and commit with a descriptive message.

Example flow

1. Work on feature X (make edits and new files)
2. Run `make test-unit` and fix any failing tests
3. Stage all related files belonging to feature X
   - `git add path/to/files`
4. Create a single commit with a descriptive message
   - `git commit -m "feat(billing): add API quota dependency to process-invoice endpoint and seed API credits"
5. Push branch and open PR (if ready), or continue with next chunk

CI tests for route-level security

- Add a CI unit that checks critical routers for presence of auth/quota dependencies.
- This is a lightweight AST-based or runtime reflection test that will fail CI if a protected endpoint loses its dependency.

Notes

- Keep commits focused and aim for 1-3 logical changes per commit.
- Do not mix unrelated formatting or linting changes in the same commit as functional changes.

