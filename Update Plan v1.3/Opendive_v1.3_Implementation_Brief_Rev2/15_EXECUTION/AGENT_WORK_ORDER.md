# Coding agent work order

1. Inspect repository, current v1.1 features and local `freefall/`; pin upstream Freefall and review license.
2. Implement M1 only. Keep a work log and make small commits.
3. Run M1 acceptance tests and provide reproducible evidence. Stop for user review.
4. After explicit approval, implement M2 only; run tests and stop for review.
5. After explicit approval, implement M3; package and run full regression.
6. Preserve user data and existing functionality. Never silently delete features.
7. Do not fabricate model benchmarks, voice accuracy, tests, timings or parity.
8. If blocked, state exact blocker and leave the current milestone in a buildable state.
9. Do not spend time on decorative UI before M1 functionality works.

Final report for each milestone: changed files, commits, tests/commands and exact outputs, screenshots/logs, known gaps and next gate. Final release report includes installer path, SHA-256, signing status and regression evidence.
