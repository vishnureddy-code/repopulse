# Changelog

## 0.5.0
- Added versioned `--json` output for local scripts, with masked file labels, daily counts, rankings, and activity shifts.
- Reject shallow clones to avoid counting an incomplete history boundary as a root commit; no fetching or repository changes.

## 0.4.0
- Added `--summary` for a quick terminal view of file rankings and activity shifts without writing HTML.
- The summary keeps paths masked by default and never prints commit IDs.

## 0.3.0
- Filter the activity comparison by All, Rising, or Cooling; the full table still works without JavaScript.
- Added an expanding search field and a moving selection pill, with reduced-motion and keyboard support.
- Regenerated the offline fictional demo.

## 0.2.0
- Added a comparison of two equal-sized commit groups to spot rising and cooling file activity.
- The comparison uses the same masked labels as file rankings and leaves existing CLI options unchanged.
- Regenerated the fictional report and added tests for masking, equal group sizes, sparse samples, and the command-line entry point.

## Initial preview
- Analyze a bounded sample of local Git history.
- Generate an offline report with an activity chart and file filter.
- Hide filenames and commit IDs by default.
- Include a reproducible fictional demo and automated tests.
