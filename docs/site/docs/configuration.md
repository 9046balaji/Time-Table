# Configuration keys

Generated from `.env.example` and `backend/app/core/config.py` `Settings` annotations. Template presence does not imply a required value. Secret-bearing defaults are redacted. Inspect `docker-compose.yml` for service overrides. Keep secrets outside source control.

Key | Backend type | Default | Sensitive | In template
--- | --- | --- | --- | ---
`ACCESS_TOKEN_EXPIRE_MINUTES` | `int` | `1440` | No | Yes
`ALGORITHM` | `str` | `'HS256'` | No | Yes
`ALLOWED_ORIGINS` | `list[str]` | `['http://localhost', 'http://127.0.0.1', 'htt...` | No | Yes
`API_V1_STR` | `str` | `'/api/v1'` | No | Yes
`ASYNCPG_STATEMENT_CACHE_SIZE` | – | – | No | Yes
`BACKEND_INTERNAL_URL` | – | – | No | Yes
`BOOTSTRAP_ADMIN_EMAIL` | `Optional[str]` | `None` | No | Yes
`BOOTSTRAP_ADMIN_PASSWORD_HASH` | `Optional[str]` | `redacted` | Yes | Yes
`BOOTSTRAP_COORDINATOR_EMAIL` | `Optional[str]` | `None` | No | Yes
`BOOTSTRAP_COORDINATOR_PASSWORD_HASH` | `Optional[str]` | `redacted` | Yes | Yes
`BOOTSTRAP_HOD_EMAIL` | `Optional[str]` | `None` | No | Yes
`BOOTSTRAP_HOD_PASSWORD_HASH` | `Optional[str]` | `redacted` | Yes | Yes
`BOOTSTRAP_SUPER_ADMIN_EMAIL` | `Optional[str]` | `None` | No | Yes
`BOOTSTRAP_SUPER_ADMIN_PASSWORD_HASH` | `Optional[str]` | `redacted` | Yes | Yes
`CALENDAR_FEED_HMAC_KEY` | – | – | Yes | Yes
`CALENDAR_FEED_HMAC_KEYS` | – | – | Yes | Yes
`CALENDAR_SEMESTER_START_DATE` | – | – | No | Yes
`CELERY_BROKER_URL` | `str` | `'redis://localhost:6379/0'` | No | Yes
`CELERY_RESULT_BACKEND` | `str` | `'redis://localhost:6379/1'` | No | Yes
`COORDINATOR_NAME` | – | – | No | Yes
`CPSAT_DISABLE_STAGE_ROOM_POOL_REDUCTION` | – | – | No | Yes
`DATABASE_URL` | `str` | `redacted` | Yes | Yes
`DB_MAX_OVERFLOW` | `int` | `10` | No | Yes
`DB_POOL_RECYCLE` | `int` | `1800` | No | Yes
`DB_POOL_SIZE` | `int` | `20` | No | Yes
`DB_POOL_TIMEOUT` | `int` | `30` | No | Yes
`DECISION_ENGINE_BACKEND` | – | – | No | Yes
`DISABLE_REDIS_BEAM_CACHE` | – | – | No | Yes
`DISABLE_STANDALONE` | – | – | No | Yes
`EPHEMERAL_BRANCH_DISABLE_REDIS` | – | – | No | Yes
`EPHEMERAL_BRANCH_REQUIRE_REDIS` | – | – | No | Yes
`EPISODIC_MEMORY_DISABLE_REDIS` | – | – | No | Yes
`FRONTEND_BASE_URL` | – | – | No | Yes
`GEMINI_API_KEY` | `Optional[str]` | `redacted` | Yes | Yes
`GEMINI_MODEL` | `str` | `'gemini-3.5-flash'` | No | Yes
`GNN_REMOTE_CHECKPOINT_PATH` | – | – | No | Yes
`GNN_REMOTE_WARM_START_ENABLED` | – | – | No | Yes
`INTERNAL_BACKEND_URL` | – | – | No | Yes
`INTERNAL_WS_URL` | – | – | No | Yes
`LAYA_DEVICE` | – | – | No | Yes
`LAYA_DISABLED` | – | – | No | Yes
`LAYA_MODELS_DIR` | – | – | No | Yes
`LAYA_REQUEST_TIMEOUT_S` | – | – | No | Yes
`LAYA_SERVICE_URL` | – | – | No | Yes
`LOG_DIR` | – | – | No | Yes
`LOG_LEVEL` | – | – | No | Yes
`MAX_UPLOAD_SIZE_BYTES` | `int` | `15 * 1024 * 1024` | No | Yes
`MAX_XLSX_COMPRESSION_RATIO` | `float` | `Field(default=100.0, ge=5.0, le=1000.0)` | No | Yes
`MAX_XLSX_MEMBER_BYTES` | `int` | `Field(default=50 * 1024 * 1024, ge=1024 * 1024)` | No | Yes
`MAX_XLSX_UNCOMPRESSED_BYTES` | `int` | `Field(default=100 * 1024 * 1024, ge=5 * 1024 ...` | No | Yes
`MAX_XLSX_ZIP_ENTRIES` | `int` | `Field(default=200, ge=10, le=5000)` | No | Yes
`MCP_ALLOWED_HOSTS` | `str` | `'localhost,localhost:8000,127.0.0.1,127.0.0.1...` | No | Yes
`METADATA_DATABASE_URL` | `Optional[str]` | `redacted` | Yes | Yes
`META_WHATSAPP_PHONE_ID` | – | – | No | Yes
`META_WHATSAPP_TOKEN` | – | – | Yes | Yes
`MIGRATION_DATABASE_URL` | – | – | Yes | Yes
`NEXT_PUBLIC_API_URL` | – | – | No | Yes
`NEXT_PUBLIC_WS_URL` | – | – | No | Yes
`NODE_ENV` | – | – | No | Yes
`NOTIFICATION_FROM_EMAIL` | – | – | No | Yes
`OTEL_ENABLED` | – | – | No | Yes
`OTEL_EXPORTER_OTLP_ENDPOINT` | – | – | No | Yes
`OTEL_SERVICE_NAME` | – | – | No | Yes
`PGBOUNCER_MODE` | – | – | No | Yes
`PLATFORM_ADMIN_DATABASE_URL` | `Optional[str]` | `redacted` | Yes | Yes
`POSTGRES_DB` | – | – | No | Yes
`POSTGRES_PASSWORD` | – | – | Yes | Yes
`POSTGRES_USER` | – | – | No | Yes
`PROJECT_NAME` | `str` | `'Automated Timetable Scheduler'` | No | Yes
`REDIS_PASSWORD` | – | – | Yes | Yes
`REDIS_URL` | `str` | `'redis://localhost:6379/0'` | No | Yes
`RL_ALNS_STATE_PATH` | – | – | No | Yes
`SECRET_KEY` | `str` | `redacted` | Yes | Yes
`SENDGRID_API_KEY` | – | – | Yes | Yes
`SQL_LOG_LEVEL` | – | – | No | Yes
`SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID` | `Optional[str]` | `redacted` | Yes | Yes
`SUBSTITUTE_OFFER_HMAC_KEYS` | `Dict[str, str]` | `redacted` | Yes | Yes
`SUBSTITUTE_OFFER_TTL_SECONDS` | `int` | `Field(default=900, ge=60, le=604800)` | No | Yes
`SYNC_DATABASE_URL` | `str` | `redacted` | Yes | Yes
`TIMETABLE_APP_PASSWORD` | – | – | Yes | Yes
`TIMETABLE_APP_USER` | – | – | No | Yes
`TIMETABLE_DISPATCH_RECONCILER_BATCH_SIZE` | – | – | No | Yes
`TIMETABLE_DISPATCH_RECONCILER_DATABASE_URL` | – | – | Yes | Yes
`TIMETABLE_DISPATCH_RECONCILER_ENABLED` | – | – | No | Yes
`TIMETABLE_DISPATCH_RECONCILER_INTERVAL_SECONDS` | – | – | No | Yes
`TIMETABLE_DISPATCH_RECONCILER_LEASE_SECONDS` | – | – | No | Yes
`TIMETABLE_EXPORT_DIR` | – | – | No | Yes
`TIMETABLE_EXPORT_MAX_BYTES_PER_TENANT` | – | – | No | Yes
`TIMETABLE_EXPORT_MAX_FILES_PER_TENANT` | – | – | No | Yes
`TIMETABLE_GENERATION_TRACE_DIR` | – | – | No | Yes
`TIMETABLE_GENERATION_TRACE_MODE` | – | – | No | Yes
`TIMETABLE_HMAC_KEY` | – | – | Yes | Yes
`TIMETABLE_HMAC_SALT` | – | – | Yes | Yes
`TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION` | – | – | No | Yes
`TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH` | – | – | No | Yes
`TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID` | – | – | No | Yes
`TIMETABLE_SOLVER_SOURCE_REVISION` | – | – | No | Yes
`TOKEN_GOVERNOR_DISABLE_REDIS` | – | – | Yes | Yes
`TOKEN_GOVERNOR_REQUIRE_REDIS` | – | – | Yes | Yes
`TRUSTED_HOSTS` | `str` | `'*'` | No | Yes
`VERSION` | `str` | `'1.0.0'` | No | Yes
`WAHA_API_KEY` | – | – | Yes | Yes
`WAHA_API_KEY_PLAIN` | – | – | Yes | Yes
`WAHA_BASE_URL` | – | – | No | Yes
`WAHA_DASHBOARD_PASSWORD` | – | – | Yes | Yes
`WAHA_DASHBOARD_USERNAME` | – | – | No | Yes
`WAHA_SESSION` | – | – | No | Yes
`WAHA_WEBHOOK_HMAC_KEY` | – | – | Yes | Yes
`WHATSAPP_GATEWAY_MODE` | – | – | No | Yes
