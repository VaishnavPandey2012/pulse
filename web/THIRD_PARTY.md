# Pulse web dependency review

Review date 2026-12-27. Run `npm --prefix web ci`, `npm --prefix web run licenses`, `npm --prefix web audit` and `npm --prefix web run build` from the repository root. The lockfile pins exact versions and package integrity hashes. The license check reads every direct, transitive and optional package record and compares each installed version and license with its lockfile record. It fails on missing non-optional packages, unknown license expressions or unreviewed runtime additions.

## Results for 0.1.0-rc.1

The Windows installation matched 26 installed packages. The lockfile covers 85 package records including optional builds for other platforms. No records lacked license metadata. The npm advisory scan reported zero known vulnerabilities on this date.

| Declared expression | Records | Included packages                                                       |
| ------------------- | ------: | ----------------------------------------------------------------------- |
| MIT                 |      68 | React, React DOM, scheduler, Vite, Rollup, esbuild and supporting tools |
| MIT OR Apache-2.0   |      11 | Biome and its platform packages                                         |
| OFL-1.1             |       2 | Inter variable and IBM Plex Mono                                        |
| ISC                 |       2 | Lucide React and picocolors                                             |
| BSD-3-Clause        |       1 | source-map-js                                                           |
| Apache-2.0          |       1 | TypeScript                                                              |

## Distribution

Keep `dist/THIRD_PARTY.txt` with every compiled dashboard and static landing build. [licenses.mjs](licenses.mjs) copies the corresponding copyright and permission notices from installed packages on every build. The output includes these items.

- React, React DOM and their scheduler under MIT, plus Vite core for the generated browser helper.
- Lucide React under ISC. Its package license also includes the MIT attribution for icons derived from Feather.
- The unmodified Latin WOFF2 files for Inter (Inter Project Authors) and IBM Plex Mono (IBM Corp., reserved name Plex), each distributed with its SIL Open Font License 1.1. They are self-hosted. Do not remove these notices or reuse a reserved font name for a modified font without permission.

The non-development lockfile also lists `@types/react` and `csstype`. These are declarations used only during compilation. Compiler, formatter and platform-specific binaries stay out of the delivered application. Do not distribute `node_modules` with a release. If packaging the development toolchain separately, review and ship its additional bundled dependency notices too.

This review covers declared package metadata and the license files of assets shipped in the browser. It does not verify the source contents of optional binaries for other operating systems. Repeat it after updating dependencies. It does not choose a license for Pulse.
