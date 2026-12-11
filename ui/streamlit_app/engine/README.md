# Vendored pipeline engine

These modules are byte-for-byte copies of the project's own pure,
already-tested business logic from `src/loading`, `src/simulate`,
`src/adjust`, `src/glob`, `src/treaty`, `src/fx`, `src/ingest`.

They're duplicated here (not imported from `src/`) because Streamlit-in-
Snowflake's deploy bundle can only include files inside the Streamlit
app's own project directory (`ui/streamlit_app/`) - it can't reach up to
the repo's top-level `src/` package.

If you change the logic in `src/`, re-copy the matching file(s) here.
There is no automated sync.
