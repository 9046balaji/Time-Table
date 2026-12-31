# System boundaries and runtime flows

The [C4 workspace](https://github.com/9046balaji/Time-Table/blob/main/docs/architecture/model/workspace.dsl) defines the actors, containers, backend components and deployment views. Use it to identify which component can answer a question before inspecting a specific request.

## Context and containers

![Users, web application, workers and storage](generated/context.svg)

Arrows describe requests or data transfers. The upper path serves interactive reads. The worker path lets scheduling continue after the browser returns. PostgreSQL holds durable state. Redis delivery and session controls create a separate failure boundary.

## Trace a scheduling request

![Request, execution and cancellation](generated/jobs.svg)

Arrows label actions. The cancellation branch signals an existing run. A competing completion can win the race. Reconcile against the durable result before retrying or showing success.

## Choose a deeper view

- [Frontend session handling](frontend.md) explains why a late response can disappear after a switch.
- [Backend transactions](backend.md) explain how a request becomes a scoped write.
- [Entity relationships](database.md) connect demand, resources and versioned output.
- [Release decisions](scheduling-engine.md#publication) distinguish a candidate from the active timetable.
- [Trust boundaries](security.md) and [decision support](ai-ml.md) describe which checks a recommendation cannot replace.

## Architectural trade-offs

Shared storage makes cross-department scheduling practical and raises the cost of a missing tenant filter. Enforce scope in both service and database layers. Asynchronous dispatch limits web request duration and introduces uncertainty between acceptance and execution. Durable identifiers and status queries let operators resolve that uncertainty.

The editable runtime views live under `docs/architecture/source` as `context.d2`, `jobs.d2` and `release.d2`. The schema extractor owns `database_erd_core.mmd`. Keep [architecture decisions](https://github.com/9046balaji/Time-Table/tree/main/docs/architecture/decisions) separate from historical inspection reports.
