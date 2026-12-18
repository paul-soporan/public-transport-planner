# Data

`sample_network.json` is a small synthetic same-day timetable used by the
loader, tests and demo. It contains seven stops, three routes and six trips.

The sample deliberately covers three planning situations:

- **Direct journeys:** `R1` and `R2` both start at `S1` (Central), so trips such
  as `T1` (Central to University) and `T3` (Central to Airport) are direct.
- **A valid one-transfer journey:** `T1` arrives at `S3` (University) at 08:20;
  `T5` departs `S3` at 08:35 and reaches `S7` (Museum) at 08:55. The stop-level
  transfer buffer at `S3` is 3 minutes, so this connection is valid.
- **A no-service case:** `S7` is the final stop on every trip that serves it and
  has no outbound service, so no journey starts at the Museum.

All times are same-day `HH:MM` values. The loader validates the timetable
structure and rejects invalid records.

The CLI `set-transfer-buffer` command loads a timetable, changes the
transfer-buffer override for an existing stop and saves the updated network
back to the chosen `--data` file. Copy the sample before testing the command so
the tracked timetable remains unchanged.
