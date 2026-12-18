EXECUTE JOB SERVICE
  IN COMPUTE POOL GRISK_POC_POOL_M
  NAME = GRISK_POC.APPS.OASIS_PIWIND_E2E_JOB
  FROM SPECIFICATION $$
spec:
  containers:
  - name: oasis-piwind-e2e
    image: /grisk_poc/apps/spcs_repo/oasis-piwind-e2e:latest
    env:
      OASIS_RUN_ID: e2e-seed-run-01
    resources:
      requests:
        cpu: 5
        memory: 20Gi
      limits:
        cpu: 6
        memory: 24Gi
$$;
