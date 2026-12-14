# Release notes

## Changes

- Move CI to the new runner pool (#2188)
- Add `tallyctl export --since` for incremental exports (#2190)
- Shell completion for zsh and fish (#2195)
- Refactor config loader into its own package (#2199)
- Remove the deprecated `--token` flag (#2201)
- Bump pytest to 8.4 (#2204)
- Default output format is now JSON (#2207)
- push: keep the last line of a file with no trailing newline (#2210)
- Honor Retry-After on HTTP 429 (#2213)
- Upgrade bundled urllib3 to 2.5.1 (#2215)
- Fix flaky test test_push_large_file (#2216)
