# End-to-end tests

Headless Playwright checks for the simulation and infrastructure code.

    ./e2e/run.sh            # start a private stack, test it, stop it
    ./e2e/run.sh --keep     # leave the stack up, so the next run starts at once
    ./e2e/run.sh --all      # add @slow (time limit) and @chaos (kill the worker, freeze Redis)
    ./e2e/run.sh --grep LTI # only matching tests
    ./e2e/run.sh --url http://localhost:8080   # test a stack that is already running

The stack is the compose project `esim-e2e` on ports 8390 to 8393, with its own
database. `run.sh --help` lists the other options.

- Accounts are new on every run. Sign-up codes are read from the Django log,
  where the dev mail settings print them (`helpers/stack.js`). A stack without
  local containers has no such log: set `E2E_USER` and `E2E_PASSWORD` there, or
  the tests that need an account are skipped.
- `--url` creates test accounts and circuits in that stack's database, and
  reloads its gallery fixture.
- Graphs are read from the chart objects, not from pixels (`helpers/pages.js`).
- LTI launches are signed by the suite itself, so no LMS is needed
  (`helpers/lti.js`). Sending grades back to an LMS is not covered.
- `test.fixme` marks a known product bug. The summary lists them.
- Tests run one at a time, because some of them fill the worker on purpose.
