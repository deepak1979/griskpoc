ALTER SERVICE GRISK_POC.APPS.GRISK_WIZARD_SPCS FROM SPECIFICATION $$
spec:
  containers:
  - name: "grisk-wizard"
    image: "btedhna-vb49016.registry.snowflakecomputing.com/grisk_poc/apps/spcs_repo/grisk-wizard-spcs:latest"
    env:
      SNOWFLAKE_WAREHOUSE: "COMPUTE_WH"
      SNOWFLAKE_DATABASE: "GRISK_POC"
      SNOWFLAKE_SCHEMA: "APPS"
    resources:
      limits:
        memory: "4Gi"
        cpu: "1"
      requests:
        memory: "2Gi"
        cpu: "1"
  endpoints:
  - name: "wizard-ui"
    port: 8501
    public: true
$$;
