# Platform API database migrations

The canonical baseline is `../../database/schema.sql` and is applied once as migration
`0000_canonical_schema`. After baseline adoption, do not edit that file to change
an already-deployed database. Add immutable SQL migrations here using the filename
format `NNNN_short_description.sql` (for example `0001_platform_foundation.sql`).

The runner applies migrations in lexical/numeric order, records SHA-256 checksums,
and commits each migration together with its ledger row in one SQLite transaction.
Never edit an applied migration; add a new forward migration instead.

Migration SQL must not include transaction-control statements. The runner owns
transaction boundaries. Test every migration against a disposable database and a
copy of canonical staging before any release. Production cutover is a separate
approval-gated operation.
