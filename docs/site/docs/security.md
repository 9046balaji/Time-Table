# Protect institutional data

A browser can submit arbitrary identifiers. A workbook can contain misleading data. A worker can resume after the original session ends. Protect each transition between these systems, including exports and cached results.

## Identity lifecycle

Provision the first platform administrator through the [controlled account procedure](deployment.md). Bind each user to a real membership and grant the minimum role. Verify identity through the institution's approved recovery channel before resetting credentials. Use authenticated password change when the user still has access. Revoke sessions on compromise or removal and test that old credentials fail.

The [authentication module](https://github.com/9046balaji/Time-Table/blob/main/backend/app/core/auth.py) distinguishes token checks from membership checks. User revocation includes tokens issued in the same millisecond as the cutoff. Treat an unavailable revocation store as an authentication incident. WebSocket clients need the ticket and membership checks for that transport.

## Authorization decisions

| Boundary | Decision to verify |
| --- | --- |
| Role assignment | May this actor grant the requested role to this account? |
| Route | Does the role dependency permit this operation? |
| Department | Is the resource within the actor's assigned scope? |
| Ownership | Is the faculty profile linked or the room explicitly assigned? |
| Review | Has the required reviewer accepted this revision? |
| Storage | Does the transaction carry a verified institution, including after commit? |

The [role guard](https://github.com/9046balaji/Time-Table/blob/main/backend/app/core/auth.py#L505-L530) treats ADMIN and INSTITUTION_ADMIN as equivalent and gives SUPER_ADMIN an override at this layer. A grant decision alone conveys no resource ownership. Check route-specific restrictions and [database isolation](database.md) separately.

Keep draft and approved self-service values distinct. Lock the parent before changing a submission. Verify that imports cannot overwrite a locked record. For maker-checker review, test the author's own attempted approval as well as an independent reviewer. Confirm the specific policy's enforcement before relying on separation of duties.

## Files, secrets and integrations

Apply [workbook checks](https://github.com/9046balaji/Time-Table/blob/main/backend/app/core/workbook_security.py) before parsing. Reject invalid archives and excessive expansion. Preserve a sanitized failure code. Never attach raw faculty data to a public issue.

Terminate TLS at the approved ingress. Verify database and backup encryption with the infrastructure owner. Keep signing keys, database credentials and provider tokens in controlled storage. Rotate one dependency at a time, update affected consumers, verify a fresh session and retire the old credential. Plan for token invalidation when changing signing keys.

Restrict outbound integrations to approved destinations. Log the actor, scoped resource, action, result and correlation identifier. Remove authorization headers, signed links, workbook contents and personal fields before sharing evidence.

## Respond to exposure

Contain the affected route or integration, preserve restricted audit evidence and notify the security owner. Establish the affected time range before restoring access. Repeat negative tests with two independent institutions. Follow the [tenant isolation procedure](runbooks.md#tenant-isolation-failure) and [dependency review](devsecops.md).
