workspace "Smart Timetable Management SaaS" "Canonical C4 architecture model extracted from repository source code (multi-institution, FastAPI, Next.js 16, PostgreSQL 16 + RLS, Redis 7, Celery, OR-Tools CP-SAT, Laya GPU)." {

    !identifiers hierarchical

    configuration {
        scope softwaresystem
    }

    model {
        # Personas
        admin = person "Institution Admin" "Manages institution onboarding, master data, academic policies, RBAC, and publication." "Role"
        coordinator = person "Dept Coordinator" "Imports workbooks, configures assignments, triggers solves, and reviews clashes." "Role"
        faculty = person "Faculty Member" "Views schedules, submits self-service availability, and responds to substitute offers." "Role"
        student = person "Student" "Views published section timetables and subscribes to signed iCal feeds." "Role"
        rm = person "Resource Manager" "Manages explicitly assigned physical rooms and lab equipment." "Role"

        # External Systems
        waha = softwareSystem "WhatsApp Gateway (WAHA)" "Self-hosted NOWEB WhatsApp REST API gateway (docker-compose service: whatsapp_gateway) for substitute offers and webhook callbacks." "External"
        gemini = softwareSystem "Gemini / LLM API (Optional)" "Optional System 2 reasoning via backend/app/services/gemini_service.py; disabled by default offline." "External,Optional"
        smartclass = softwareSystem "SmartClass IoT Telemetry" "External classroom camera / sensor telemetry ingested via /api/v1/telemetry." "External"
        calendarClient = softwareSystem "Calendar Clients" "Google Calendar, Outlook, and Apple Calendar consuming HMAC-signed .ics feeds." "External"

        # Main System
        timetable = softwareSystem "Smart Timetable Management Platform" "Configurable multi-institution SaaS timetable generation, validation, approval, publishing, and export platform." {

            !docs ..
            !adrs ../decisions

            properties {
                structurizr.inspection.model.softwaresystem.documentation ignore
                structurizr.inspection.model.softwaresystem.decisions ignore
            }

            nginx = container "Nginx Reverse Proxy" "TLS termination template, rate limiting (api_limit/solver_limit), gzip, WebSocket upgrade, signed-token log redaction, security headers." "Nginx Alpine (docker/nginx/nginx.conf)" "Gateway"

            frontend = container "Web Application UI" "15 App Router routes: /, /schedule, /configure, /ai-scheduler, /agent, /analytics, /academic-policies, /constraints, /export, /import, /onboarding, /self-service, /settings, /substitute, /telemetry." "Next.js 16.5.3, React 19.3.1, TypeScript 5.6, TanStack Query, Zustand" "WebApp"

            backend = container "FastAPI ASGI Backend" "29 API v1 router modules, Pydantic v2 validation, JWT auth & Redis 7 revocation, tenant context & PostgreSQL RLS, RFC 7807 errors, optional MCP v2 endpoint." "Python 3.11, FastAPI 0.136.0, SQLAlchemy async" "Backend" {
                authModule = component "Auth & RBAC Middleware" "JWT verification, issued_at_ms <= revoked_at boundary check, role guards (ADMIN, INSTITUTION_ADMIN, DEPT_COORDINATOR, RESOURCE_MANAGER)." "backend/app/core/auth.py"
                tenantModule = component "Tenant Context & RLS" "Sets transaction-local app.current_institution_id via set_config(..., true); fails closed on missing tenant." "backend/app/core/database.py, tenant_context.py"
                apiRouters = component "API v1 Router Layer" "28 domain routers mounted under /api/v1 with explicit role & tenant dependencies." "backend/app/api/v1/router.py"
                servicesLayer = component "Domain Services Layer" "Academic policies, master data CRUD/bulk/preflight, self-service lock enforcement, durable solve jobs, exports, analytics, multi-agent consensus." "backend/app/services/*"
                solverBridge = component "Solver & Validator Bridge" "Coordinates CP-SAT, LNS repair, GA, Benders, Hopcroft-Karp room allocation, O(N) ConflictChecker, and O(1) ScheduleIndexStore." "backend/solver/*"
                excelParser = component "Workbook Parser & Exporter" "OOXML magic/ZIP-bomb guarded .xlsx ingestion and institutional Excel/PDF/ZIP/iCal export." "backend/parser/*"
                mcpV2 = component "MCP v2 Server (Conditional)" "Authenticated MCP SDK v2 server mounted under FastAPI lifespan when pinned mcp==2.3.0 is present." "backend/app/services/mcp_v2_server.py"
            }

            celeryWorker = container "Celery Worker" "Async prefork task execution across celery, solver, and notifications queues (concurrency=2, acks_late=true)." "Celery 5, Python 3.11" "Worker"
            celeryBeat = container "Celery Beat Scheduler" "Periodic cron scheduler polling analytics_reports.poll_due every 60 seconds." "Celery Beat" "Worker"
            dispatchReconciler = container "Dispatch Reconciler (Profile-Gated)" "Optional durable solve-dispatch reconciler under compose profile dispatch-reconciler; disabled by default." "Python Module" "Worker,Optional"

            layaGpu = container "Laya System 1 Engine (PROTECTED)" "On-premise ModernBERT-large 421M typed-decisions inference service (choice, score, noul). Protected containers: vfstr_laya_cpu (CPU default since e103cc4d) and vfstr_laya_gpu." "PyTorch, FastAPI, Port 8001/8002" "AI"

            pgbouncer = container "PgBouncer Connection Pooler" "Transaction-mode pooling (MAX_CLIENT_CONN=5000, DEFAULT_POOL_SIZE=50, SCRAM-SHA-256)." "PgBouncer" "Database"
            postgres = container "PostgreSQL 16 Database" "Authoritative persistence: 42 SQLAlchemy model modules, 59 Alembic migrations, non-privileged timetable_app role, Row-Level Security." "PostgreSQL 16 Alpine" "Database"
            redis = container "Redis 7 Broker & Cache" "Celery broker (DB 0), result backend (DB 1), pub/sub, caching, and rate-limit support." "Redis 7 Alpine" "Cache"
        }

        # Relationships: Personas -> System
        admin -> timetable.nginx "Configures institution, policies, users, publishes timetables" "HTTPS/HTTP"
        coordinator -> timetable.nginx "Imports data, runs solves, validates drafts" "HTTPS/HTTP"
        rm -> timetable.nginx "Updates assigned rooms" "HTTPS/HTTP"
        faculty -> timetable.nginx "Views schedule, self-service, substitute offers" "HTTPS/HTTP"
        student -> timetable.nginx "Views published timetable" "HTTPS/HTTP"
        calendarClient -> timetable.nginx "Polls signed /api/v1/calendar/signed/{token}.ics" "HTTPS/HTTP"
        smartclass -> timetable.nginx "Posts occupancy telemetry" "HTTPS/HTTP"

        # Gateway Routing
        timetable.nginx -> timetable.frontend "Routes / and /_next/static/" "HTTP :3000"
        timetable.nginx -> timetable.backend "Routes /api/, /api/v1/solve, /health, /ready, WebSockets" "HTTP/WS :8000"

        # Frontend -> Backend
        timetable.frontend -> timetable.backend "Calls REST API & WebSockets via /api proxy" "JSON/WS"

        # Backend internal component flows
        timetable.backend.apiRouters -> timetable.backend.authModule "Authenticates & authorizes" "FastAPI Depends"
        timetable.backend.apiRouters -> timetable.backend.tenantModule "Establishes RLS tenant scope" "FastAPI Depends / SQLAlchemy"
        timetable.backend.apiRouters -> timetable.backend.servicesLayer "Delegates business logic" "Python Call"
        timetable.backend.servicesLayer -> timetable.backend.solverBridge "Invokes CP-SAT / validation" "Python Call / OR-Tools"
        timetable.backend.servicesLayer -> timetable.backend.excelParser "Parses / exports .xlsx & PDF" "Python Call / OpenPyXL"
        timetable.backend.mcpV2 -> timetable.backend.servicesLayer "Exposes safe timetable tools" "Python Call / MCP SDK v2"

        # Backend -> Infrastructure & Workers
        timetable.backend -> timetable.pgbouncer "Async & sync SQL queries (timetable_app role)" "TCP :6432"
        timetable.backend -> timetable.redis "Queues jobs, reads cache, WebSocket pub/sub" "TCP :6379"
        timetable.backend -> timetable.layaGpu "System 1 typed-decision inference" "HTTP :8001"
        timetable.backend -> waha "Dispatches substitute WhatsApp messages" "HTTP :3000"
        waha -> timetable.backend "Webhook callbacks (HMAC verified)" "POST /api/v1/agent/substitute/webhook"
        timetable.backend -> gemini "Optional System 2 reasoning (when configured)" "HTTPS"

        # Worker & DB relationships
        timetable.celeryWorker -> timetable.redis "Consumes celery, solver, notifications queues" "TCP :6379"
        timetable.celeryWorker -> timetable.pgbouncer "Persists solve results & outbox state" "TCP :6432"
        timetable.celeryWorker -> timetable.layaGpu "Decision triage during async repair" "HTTP :8001"
        timetable.celeryWorker -> waha "Sends queued substitute notifications" "HTTP :3000"
        timetable.celeryBeat -> timetable.redis "Schedules periodic report poll task" "TCP :6379"
        timetable.dispatchReconciler -> timetable.postgres "Polls durable outbox (dedicated role)" "TCP :5432"
        timetable.dispatchReconciler -> timetable.redis "Re-enqueues stalled jobs" "TCP :6379"
        timetable.pgbouncer -> timetable.postgres "Transaction-pooled SQL connections" "TCP :5432"

        # Deployment Environment (Docker Compose)
        deploymentEnvironment "Docker Compose (Local/Self-Hosted)" {
            deploymentNode "Docker Host" "Single-host Compose runtime (docker-compose.yml)" "Docker Engine" {
                deploymentNode "Edge & Web Network" "Public ports: 80, 8080 (nginx); 127.0.0.1:3000 (waha); 8002 (laya_gpu)" "Docker Bridge Network" {
                    containerInstance timetable.nginx
                    containerInstance timetable.frontend
                    containerInstance timetable.backend
                }
                deploymentNode "Async Workers" "Background task execution containers consuming Redis queues" "Celery / Python 3.11" {
                    containerInstance timetable.celeryWorker
                    containerInstance timetable.celeryBeat
                }
                deploymentNode "Data Plane (Internal Only — Zero Host Ports)" "Persistent relational store, connection pooler, and in-memory broker/cache with no published host ports" "Docker Internal Network" {
                    containerInstance timetable.pgbouncer
                    containerInstance timetable.postgres
                    containerInstance timetable.redis
                }
                deploymentNode "Laya Inference (PROTECTED)" "Dedicated inference container vfstr_laya_cpu (default since e103cc4d) / vfstr_laya_gpu serving ModernBERT-large typed decisions" "PyTorch CPU/CUDA" {
                    containerInstance timetable.layaGpu
                }
                deploymentNode "External Messaging Gateway" "Self-hosted WhatsApp REST API gateway container bound to loopback 127.0.0.1:3000" "WAHA NOWEB Container" {
                    softwareSystemInstance waha
                }
            }
        }
    }

    views {
        systemContext timetable "SystemContext" "C4 Level 1 — System Context for Smart Timetable Management SaaS" {
            include *
            autoLayout lr
        }

        container timetable "Containers" "C4 Level 2 — Container Architecture (Docker Compose Services)" {
            include *
            autoLayout lr
        }

        component timetable.backend "BackendComponents" "C4 Level 3 — FastAPI Backend Component Architecture" {
            include *
            autoLayout tb
        }

        deployment timetable "Docker Compose (Local/Self-Hosted)" "Deployment" "Docker Compose Runtime & Zero-Trust Port Exposure" {
            include *
            autoLayout lr
        }

        styles {
            element "Element" {
                fontSize 22
            }
            element "Person" {
                shape Person
                background #1e3a5f
                color #ffffff
            }
            element "Software System" {
                background #0f766e
                color #ffffff
            }
            element "External" {
                background #475569
                color #ffffff
            }
            element "Optional" {
                border dashed
                opacity 85
            }
            element "Container" {
                background #0e7490
                color #ffffff
            }
            element "Gateway" {
                background #0369a1
                color #ffffff
            }
            element "WebApp" {
                shape WebBrowser
                background #2563eb
                color #ffffff
            }
            element "Backend" {
                background #0f766e
                color #ffffff
            }
            element "Worker" {
                background #4f46e5
                color #ffffff
            }
            element "AI" {
                background #b45309
                color #ffffff
            }
            element "Database" {
                shape Cylinder
                background #1d4ed8
                color #ffffff
            }
            element "Cache" {
                shape Cylinder
                background #b91c1c
                color #ffffff
            }
            element "Component" {
                background #e0f2fe
                color #0f172a
                stroke #0284c7
            }
        }
    }
}
