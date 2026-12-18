# GRisk Wizard on Snowpark Container Services — the "service principal" model

Same wizard, same backend as [`ui/streamlit_app/`](../streamlit_app/) (Streamlit-in-Snowflake).
This folder exists to compare **two different Snowflake access models** for
the identical pipeline, not to replace the SiS version:

| | `ui/streamlit_app/` (Streamlit-in-Snowflake) | `ui/streamlit_spcs/` (this folder) |
|---|---|---|
| How it gets a Snowpark session | `get_active_session()` | OAuth token SPCS injects at `/snowflake/session/token` |
| Whose identity runs every query | **the viewer's own** Snowflake login/role | **one shared service role** — SPCS's default "owner's rights" mode |
| Who needs direct grants on `GRISK_POC` tables | every tester | nobody — only the service's own role |
| Hosting | Snowflake-managed Streamlit runtime | a Docker container you build, on a compute pool |

**What this does *not* change:** opening the app's URL in a browser still
goes through Snowflake's own login screen by default, same as the SiS app
today (SPCS's public-endpoint docs: unauthenticated requests get redirected
to Snowflake sign-in). SPCS's "caller's rights" mode exists too, and would
behave like the SiS version — this build deliberately uses the *default*
owner's-rights mode instead, to show the other model side-by-side. So the
real difference being demonstrated is **who the app's own database queries
run as**, not whether end users need a Snowflake login at all.

Code-wise, `app.py`/`pipeline_snowpark.py`/`engine/` are the exact same
business logic as `ui/streamlit_app/` — only `app.py`'s top 20 lines
(how it gets `session`) differ. See `app.py`'s module docstring.

## Status: deployed and running

This has been run end-to-end on this PoC's own account — `GRISK_APP_ROLE`,
`GRISK_POC_POOL`, the `SPCS_REPO` image repository, and the service itself
(`GRISK_POC.APPS.GRISK_WIZARD_SPCS`) all exist and `SYSTEM$GET_SERVICE_STATUS`
reports `READY`. `service_spec.yaml`'s `image:` line holds the real
(non-placeholder) repository URL this account ended up with. The commands
below are exactly what was run, and exactly what to re-run on a **fresh**
account to reproduce this from scratch — see
[`../../DEPLOYMENT.md`](../../DEPLOYMENT.md) section 3 for the same steps in
context with the rest of the rebuild.

### 1. A dedicated role for the service (the actual "service principal")

```sql
USE ROLE ACCOUNTADMIN;  -- or whichever role can grant on GRISK_POC today

CREATE ROLE IF NOT EXISTS GRISK_APP_ROLE;

GRANT USAGE ON WAREHOUSE COMPUTE_WH TO ROLE GRISK_APP_ROLE;
GRANT USAGE ON DATABASE GRISK_POC TO ROLE GRISK_APP_ROLE;
GRANT USAGE ON ALL SCHEMAS IN DATABASE GRISK_POC TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.LANDING TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.STAGING TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.SIMULATION TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.PRODUCTION TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.AUDIT TO ROLE GRISK_APP_ROLE;
GRANT CREATE FUNCTION ON SCHEMA GRISK_POC.APPS TO ROLE GRISK_APP_ROLE;  -- the XL-treaty UDTF registers here
GRANT CREATE SERVICE ON SCHEMA GRISK_POC.APPS TO ROLE GRISK_APP_ROLE;
GRANT CREATE IMAGE REPOSITORY ON SCHEMA GRISK_POC.APPS TO ROLE GRISK_APP_ROLE;
GRANT USAGE ON COMPUTE POOL GRISK_POC_POOL TO ROLE GRISK_APP_ROLE;      -- reusing the pool oasis-poc already created
GRANT READ, WRITE ON STAGE GRISK_POC.APPS.UPLOADS_STAGE TO ROLE GRISK_APP_ROLE;  -- the XL-treaty UDTF registration writes here every run

-- If GRISK_XL_REINSTATEMENT_UDTF already exists (created earlier by a
-- different role, e.g. via the SiS app), GRISK_APP_ROLE's own
-- CREATE OR REPLACE FUNCTION on every run fails until it owns it:
GRANT OWNERSHIP ON FUNCTION GRISK_POC.APPS.GRISK_XL_REINSTATEMENT_UDTF(NUMBER, NUMBER, FLOAT, FLOAT, FLOAT, FLOAT)
  TO ROLE GRISK_APP_ROLE COPY CURRENT GRANTS;

GRANT ROLE GRISK_APP_ROLE TO ROLE <your own admin role, so you can inspect/drop things>;
```

This is the point of the exercise: this one narrow role is the *only*
identity that ever touches `GRISK_POC` data through this app, no matter who
opens the URL — compare that to today's SiS app, where every tester needs
these same grants personally.

### 2. An image repository, and build + push the image

```sql
USE ROLE GRISK_APP_ROLE;
CREATE IMAGE REPOSITORY IF NOT EXISTS GRISK_POC.APPS.SPCS_REPO;
SHOW IMAGE REPOSITORIES IN SCHEMA GRISK_POC.APPS;  -- note repository_url, e.g. <org>-<account>.registry.snowflakecomputing.com/grisk_poc/apps/spcs_repo
```

```powershell
docker build -t grisk-wizard-spcs:latest .
snow spcs image-registry login -c chubb_grisk
docker tag grisk-wizard-spcs:latest <repository_url>/grisk-wizard-spcs:latest
docker push <repository_url>/grisk-wizard-spcs:latest
```

Update `service_spec.yaml`'s `image:` line with the real repository URL
(lowercase, as Snowflake reports it) for **your** account — the committed
file holds this PoC's own account's URL, which will not resolve on a
different account.

### 3. Create the service (as `GRISK_APP_ROLE`, so it owns it)

```sql
USE ROLE GRISK_APP_ROLE;
ALTER COMPUTE POOL GRISK_POC_POOL RESUME IF SUSPENDED;

CREATE SERVICE GRISK_POC.APPS.GRISK_WIZARD_SPCS
  IN COMPUTE POOL GRISK_POC_POOL
  FROM SPECIFICATION_FILE = 'service_spec.yaml';

CALL SYSTEM$GET_SERVICE_STATUS('GRISK_POC.APPS.GRISK_WIZARD_SPCS');
SHOW ENDPOINTS IN SERVICE GRISK_POC.APPS.GRISK_WIZARD_SPCS;  -- gives you the ingress_url to open
```

Anyone with `USAGE` on the service and a valid Snowflake login can open
that `ingress_url` — their own role never touches `GRISK_POC`, only
`GRISK_APP_ROLE` does, inside the container.

### 4. Tear down when done comparing

```sql
DROP SERVICE GRISK_POC.APPS.GRISK_WIZARD_SPCS;
-- compute pool is shared with oasis-poc's job service - leave it, or:
-- ALTER COMPUTE POOL GRISK_POC_POOL SUSPEND;
```

## Open questions worth your call before provisioning

- **Reuse `GRISK_POC_POOL`** (what oasis-poc's job service already uses) or
  create a dedicated pool? Reusing is simpler and this is a lightweight
  Streamlit container; a dedicated pool only matters if you want to test
  compute isolation too.
- **Tighten the grants further** — the SQL above grants on whole schemas
  for simplicity; a real deployment would grant on specific tables/views
  only, and probably use a role hierarchy rather than one flat role.
