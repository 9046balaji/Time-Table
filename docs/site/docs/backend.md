# Backend request and job lifecycle

FastAPI owns the HTTP boundary. Academic services translate institutional rules into persisted state. Solver code consumes scheduling inputs and returns candidates. This separation lets a worker compute for longer than an HTTP timeout while the API continues to serve status requests.

## Trace a protected change

1. The [application](https://github.com/9046balaji/Time-Table/blob/main/backend/main.py) mounts the v1 router. At PostgreSQL startup it probes required tables and columns. A schema failure can stop the process before any request arrives.
2. [Router dependencies](https://github.com/9046balaji/Time-Table/blob/main/backend/app/api/v1/router.py) establish identity and tenant context for protected routes. Request schemas check shape. Route and service checks enforce roles, department scope, ownership and record state.
3. The [database dependencies](https://github.com/9046balaji/Time-Table/blob/main/backend/app/core/database.py#L505-L565) supply a scoped session. The write path must commit deliberately. An exception rolls back pending work. A later rollback cannot undo an earlier commit.
4. Return the persisted identifier and reload through the same tenant scope. Domain errors can use problem details. HTTP exceptions can carry a string or structured detail. Preserve the status and machine code when reporting errors.

## Concurrent changes

For a room submission, lock the parent room before changing submission state. Check self-service locks inside the transaction for individual edits, bulk updates and imports. With automatic flushing disabled, flush new rows before a query must see them. For a physical room swap, keep both update phases inside one transaction so the unique slot constraint remains effective.

On a conflict, reload the latest revision and ask the caller to reconcile changes. Retrying an earlier write blindly can overwrite the state that caused the conflict.

## Asynchronous work

A solve request returns an acceptance response. Track the durable job separately from Redis delivery and Celery execution. The worker needs the same institution context as the caller. The optional dispatch reconciler handles dispatch work when enabled. Check job state, queue subscription and worker health before retrying. Cancellation is cooperative and can race with completion.

Keep inference and outbound notification failures separate from the database result. A missing notification cannot establish that a write failed. See [incident procedures](runbooks.md).

## Extend a workflow

Add a request schema, route dependency and service method. Place cross-record invariants in the service used by every entry point. Test a permitted write with independent read-back, a foreign institution, a locked row, a stale revision and rollback after a partial operation. Regenerate the [contract](apis.md) and update the matching client and user procedure.
