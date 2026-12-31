"""Deployment Architecture Diagram for Smart Timetable Management SaaS.

Generated with mingrammer/diagrams + Graphviz.
Derived directly from docker-compose.yml and docker/nginx/nginx.conf.
"""
from pathlib import Path
from diagrams import Cluster, Diagram, Edge
from diagrams.onprem.client import Users
from diagrams.onprem.compute import Server
from diagrams.onprem.database import PostgreSQL
from diagrams.onprem.inmemory import Redis
from diagrams.onprem.network import Nginx
from diagrams.onprem.queue import Celery
from diagrams.programming.framework import FastAPI, React

OUT_DIR = Path(__file__).resolve().parent.parent / "generated" / "png"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_BASE = str(OUT_DIR / "deployment_architecture")

graph_attr = {
    "fontsize": "18",
    "fontname": "Segoe UI",
    "bgcolor": "white",
    "pad": "0.5",
    "splines": "ortho",
    "nodesep": "0.6",
    "ranksep": "0.8",
}

with Diagram(
    "Smart Timetable Management — Docker Compose Deployment",
    filename=OUT_BASE,
    show=False,
    direction="LR",
    outformat="png",
    graph_attr=graph_attr,
):
    users = Users("Admins / Faculty /\nStudents / IoT")

    with Cluster("Docker Host (docker-compose.yml)"):
        with Cluster("Edge Gateway (Ports 80 / 8080)"):
            nginx = Nginx("vfstr_nginx\n(rate limit + headers)")

        with Cluster("Application Tier (Internal Ports Only)"):
            frontend = React("vfstr_frontend\nNext.js 16 (:3000)")
            backend = FastAPI("vfstr_backend\nFastAPI (:8000)")

        with Cluster("Async Worker Tier"):
            worker = Celery("vfstr_celery_worker\n(celery/solver/notifications)")
            beat = Celery("vfstr_celery_beat\n(60s cron)")

        with Cluster("AI Inference Tier (PROTECTED)"):
            laya = Server("vfstr_laya_cpu (default)\n/ vfstr_laya_gpu\nModernBERT 421M")

        with Cluster("Data Plane (Zero Host Ports)"):
            pgbouncer = PostgreSQL("vfstr_pgbouncer\ntx pool (:6432)")
            postgres = PostgreSQL("vfstr_postgres\nPostgreSQL 16 + RLS\n(:5432)")
            redis = Redis("vfstr_redis\nRedis 7 (:6379)")

        with Cluster("Messaging Gateway (127.0.0.1:3000)"):
            waha = Server("vfstr_whatsapp_gateway\nWAHA NOWEB")

    users >> Edge(label="HTTP/WS") >> nginx
    nginx >> Edge(label="/") >> frontend
    nginx >> Edge(label="/api") >> backend
    frontend >> Edge(label="SSR / API") >> backend

    backend >> Edge(label="SQL :6432") >> pgbouncer
    pgbouncer >> Edge(label=":5432") >> postgres
    backend >> Edge(label="broker/cache") >> redis
    backend >> Edge(label="System 1") >> laya
    backend >> Edge(label="outbound") >> waha
    waha >> Edge(label="HMAC webhook", style="dashed") >> backend

    beat >> Edge(label="schedule") >> redis
    redis >> Edge(label="consume") >> worker
    worker >> Edge(label="SQL :6432") >> pgbouncer
    worker >> Edge(label="triage") >> laya
    worker >> Edge(label="notify") >> waha
