# Plan and publish a timetable

Coordinate teaching across departments that share instructors, classrooms and laboratories. The scheduler turns approved teaching requirements into a candidate timetable. Coordinators can investigate gaps, compare versions and request publication. Students and faculty need the released version for their own section or teaching assignment.

## Start with your role

- **Setting up a college?** [Configure an institution](user-guide.md) and check its first teaching week.
- **Preparing a timetable?** [Resolve missing data and review a candidate](scheduling.md).
- **Teaching, managing rooms or attending classes?** [Submit availability or find a class](self-service.md).
- **Joining engineering?** [Set up a development environment](developer-guide.md) or [make a first API request](apis.md).
- **On call?** [Check readiness](deployment.md) and [select an incident procedure](runbooks.md).

## What determines the result

Each institution supplies its calendar, resources and rules. A working day can have different periods across shifts. A free room in one department may already be occupied by another. The [scheduling engine](scheduling-engine.md) considers these shared constraints. A solution can still be incomplete or stale when someone tries to publish it.

The browser calls FastAPI. PostgreSQL holds the academic records and versions. Workers run lengthy jobs outside the request. [Trace these boundaries](architecture-diagrams.md) before diagnosing a delay.

## Version and scope

This handbook follows the repository checkout and the v1 HTTP contract. Match the documentation to the deployed revision before an upgrade. The contract version does not specify a release support window. See [release review](devsecops.md) for the evidence required to promote a build.
