# exiD B1 source-aligned native diagnostic

This records the completed B1-only diagnostic for the frozen exiD v2.1 cohort. It uses the accepted preparation commit `197c286a7ccc711548172c7c1f28ae6a510b57a1`, capture runner `exid-frame-once-v2`, one numeric thread, CPU only, and `continue_goal4` / GOAL_CONTINUE over 91 observations and 90 transitions. The diagnostic does not establish research admission. B2 was not started.

## Frozen inputs and machine evidence

| Artifact | SHA-256 |
|---|---|
| B1 candidate manifest | `fb8430418aa60ef897bcef1bb5117ffbb99b829463658ff4c19718a572466759` |
| W5a protocol v4 | `bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07` |
| Source discovery receipt | `be8c8a5eeaf27428fa2ddf3746c545cbb7a958de456c897699d7a86972fc11ec` |
| B1 conversion report | `d98129112dc8f50d56a56b36270e55babe9199a1e6e3ca601726b8529aa5ec75` |
| B1 native-input binding | `a3e459716be174a9db62322157d7d094189c47e05afb600897074d68a78102e8` |
| Offline physical receipt v2 | `e86d0ee792a7b1c7776327dad4b13fdd7b3b4721a16a147611c853632ce9871e` |
| Capture runner source | `c8e5dcd4161ff5dc157f959dd6b17b199d2f82a83ef1e9845a08717b4039ecc` |

Ignored output root: `runs/geographic_failure_multidataset/levelx_batch_validation/exid_B1_native_v1/`. Its `batch_summary.json` (SHA-256 `b3311f91a6e66ebe7a80f28320bee92a7780fcbc47a0f9153a65a31cd55b2d51`) contains all 12 frozen rows, full native receipt and report hashes, output-tree hashes, runtime/error metrics, and raw actor-lifetime counts. `native_commands.txt` (SHA-256 `57126a43f59ecf43cbae293453797f0bacb2e9c616083973031e2dd4f50fa0a2`) preserves the eight successful invocations. Each tree hash uses the accepted W3 sorted-file recipe: hash each relative path with its 4-byte big-endian length, followed by the 8-byte big-endian content length and file bytes.

## Frozen 12-row disposition

All 12 source phases pass the accepted source gate. The directed-chain field reflects the transitions recorded in the frozen source evidence; it does not enumerate alternate routes. The two lane-change rows have a dashed lateral and are not classified as directed-successor chains. Converter sample-85 reachability remains a separate gate.

| Rank | Candidate ID | Family | Recorded directed chain | Converter goal 85 | Disposition |
|---:|---|---|:---:|:---:|---|
| 1 | `a2d72c72c6a7451f549ab830887d309f1ca6c5eeca511fd9be1d7998e6bb1f0b` | Following | Yes | Yes | Native diagnostic supported |
| 2 | `3290cc3e3ca582956558769799953890baa775d278082fcb3cf2940035cc9086` | Following | Yes | Yes | Native diagnostic supported |
| 3 | `b0e9ec6f6f40efb098cc407708047736915bc1cf4fe7096ae1baacc9592258a1` | Lane change | No, dashed lateral | No | Not run: goal-85 route and converter scope gates |
| 4 | `8e1e03183141e10d5c75003748a80c1951471adfcdea1de30d564260ab33de9f` | Lane change | No, dashed lateral | No | Not run: goal-85 route and converter scope gates |
| 5 | `20019f35a97a63f025beb20b798e08fbab4a8710c9f73e0fd8b3d92bf13ede3a` | Following | Yes | Yes | Not run: ego footprint outside drivable union (34 samples) |
| 6 | `15e2190731fb65efcf50fb0a0dd1b1eea05390913a08cba72c9c1e66ed727133` | Following | Yes | Yes | Native diagnostic supported |
| 7 | `2245f18bf2cefe868e71baa459ef08f69037a2d0115f2b13627d2e924fa2e2f7` | Following | Yes | Yes | Native diagnostic supported |
| 8 | `409dc763740ec6030c38591eefa212eaed237546832b60faab6bc57d6abbd17a` | Following | Yes | Yes | Native diagnostic supported |
| 9 | `14e6f7c02a6e6356908135cefe11fd1486fa5b33d8e6d3e5dc2eb0b08c21dcae` | Following | Yes | Yes | Native diagnostic supported |
| 10 | `72d51b4f76aad638b5869c355af4c5cc00703573f7ddad0c8b1687d02652ae28` | Following | Yes | Yes | Native diagnostic supported |
| 11 | `49238cb4faa98c4f68e328beead2f3c23074192a52b1a2f86a92d5c7d7ba0316` | Following | Yes | Yes | Native diagnostic supported |
| 12 | `414906c424daa4b6ca2eff7d3307d5847303143dafea41be6e1bec81d41c0d91` | Following | Yes | Yes | Not run: dimensions imputed for actor 69 |

The eight launched rows all returned code 0 with `source_aligned_native_fidelity_supported_diagnostic_only`. Binding, runtime, effective settings, source masks, and fixed-clock checks passed for each; every capture has 91 observations and 90 transitions. There were no assessor blockers. Maximum source-aligned position error was `6.156728974931577e-05 m` (strict limit `1e-4 m`); maximum heading error was `2.383365380609348e-07 rad` (strict limit `1e-4 rad`). Ego collision, offroad, and terminal/removal event counts were zero across all eight.

The runner recorded 87 `late_birth: true` actor records with native presence during captured steps 0–90, and 249 source-exit records. Missing valid native presence and invalid-source/native presence counts were zero. These are bounded observations within the saved 91-frame captures; the report makes no claim about actors appearing after step 90. Across all actor records the runner also reports zero vehicle-collision/offroad counts and 3,185 removed/stopped state flags; those flags remain reported evidence and were not used as an ego gate.

## Execution notes

Rank 1 was completed before the account cutoff and verified in place; it was not rerun. Ranks 2, 6, 7, 8, 9, 10, and 11 then ran serially to fresh row directories. One rank-11 command had an argument-parse error before native-stage execution and created no row output; its log remains `rank_11.time.log`. The sole rank-11 native launch is recorded in `rank_11.native.time.log`.

The eight launches used about 135 seconds total wall time, with peak RSS 436,192 KiB. Four physical exclusions remained unlaunched, there were no replacements, no retries, and B2 remains absent. All diagnostic outputs retain `research_admission: not_established`.
