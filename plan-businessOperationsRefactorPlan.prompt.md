// ...existing code...
 Next immediate actions I will take (if you want me to continue coding now):
 - Create the data models and DB migrations (if any) for API Keys and invoices (small PR) — Sprint 1 task.
 - Implement atomic quota reservation improvements in `SubscriptionService` (if not complete) and add tests.
 
 - Observations & next steps
 ...
+Testing note (important for test discovery):
+- When adding new unit tests under `tests/unit/`, ensure the test file or test functions include the unit marker so the `make test-unit` target will select them. Use either:
+  - `pytestmark = pytest.mark.unit` at top-level in the test file, or
+  - annotate individual tests with `@pytest.mark.unit`.
+  If tests are missing this marker they will be deselected by the test-runner invocation which uses `-m unit` and appear to be "missing" during local test runs.
+
+This guidance should be included into any future test-writing conventions and in the self-improving code/context prompt generation logic so we avoid accidental deselection of unit tests.

