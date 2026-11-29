# W3a scratch native birth capsule

This capsule contains the frozen W3a protocol and the scratch runner with the same native instrumentation used by the completed local experiment. It contains no source scenario, map, checkpoint, native binary, trace, or generated run output.

The frozen protocol used for execution is preserved unchanged in the ignored experiment output and has SHA-256 `1fa7d1eeb14f5e85f33d99d8e0633754784745682213b48b74cb01748294ba71`. The runner used for execution has SHA-256 `30d49b8195ec0b9a47962be5b29b71f0334f07967247b662aedab224dbbbff2c`. The tracked runner is a portable copy: only the five path constants at its top were changed to discover the repository or accept `GEOTRANSFER_PROJECT`, `GEOTRANSFER_BENCH`, `GEOTRANSFER_W3A_WORKTREE`, and `GEOTRANSFER_W3A_OUT`. The instrumentation and capture logic are otherwise byte-for-byte identical to the executed runner.

The two candidate trees and their `input_receipt.json`, INI receipts, captured traces, logs, and machine indexes remain in local ignored output at `runs/geographic_failure_multidataset/native_birth/`. For a replay, prepare fresh accepted candidate trees and a separate project worktree; write a local input receipt pointing to those trees and verify all recorded source/map hashes before launching. The runner refuses to overwrite existing cell artifacts. Run each cell serially and redirect stdout/stderr as specified in `PRE-REGISTRATION.md`.

The default repository layout expects BehaviorBench at `../behavior-bench` and the project virtualenv at `.venv`. Override the paths with the environment variables above when needed. This capsule is experimental: it was frozen for two specific late-birth examples and is not a general simulator runner.

Executed runner SHA-256: `30d49b8195ec0b9a47962be5b29b71f0334f07967247b662aedab224dbbbff2c`
Tracked portable runner SHA-256: `133f6519507cde98b08102dd696e45685bff89c941aa3a5e3c87b1ef49b2716a`
