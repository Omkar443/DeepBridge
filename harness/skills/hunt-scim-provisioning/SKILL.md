---
name: hunt-scim-provisioning
description: "Assess SCIM provisioning, group-to-role mapping, enterprise SSO/JIT identity linkage and deprovisioning in an authorized SaaS audit. Use when an observed integration creates, updates or disables accounts across identity domains."
metadata:
  domain: web
---

# SCIM and enterprise provisioning

Test the boundary between the provisioning client, service provider tenant,
directory identity and application account. Use disposable users/groups and
authorized tenant-admin contexts; provisioning commonly changes real access.

## Establish the integration contract

Identify the observed SCIM base path, authentication method, tenant selection,
supported resources/operations and intended group-role mapping. Read capabilities
such as ServiceProviderConfig only where exposed in scope. A readable schema or
predictable resource ID alone does not demonstrate missing authorization.

Record provider identity and stable subject mappings separately from email,
userName and externalId. externalId is assigned by the provisioning client and
must be interpreted within its provisioning domain; it is not a universal,
globally verified identity. Email is mutable and may be unverified.

## Test with one disposable identity at a time

1. Baseline create/read/update/deactivate in the authorized tenant. Observe the
   resulting application identity, membership and effective role.
2. Check resource reads, filtered lists, PATCH/PUT, groups and supported bulk
   operations using an owned second tenant or unauthorized role. Change one
   tenant/resource selector at a time. Enumerated IDs are not proof of access.
3. Compare single and bulk authorization, per-operation failures and partial
   state. An HTTP success envelope can contain failed bulk operations. Do not
   assume a multi-operation request is transactional.
4. Inspect identity linkage during JIT login and SCIM updates: renamed email,
   email reuse, same email under another issuer, invitation preexistence and
   reactivation. Look for improper merging or reassignment of an existing owned
   account. Confirm issuer/subject and tenant bindings rather than requiring all
   valid federation designs to use one exact identifier scheme.
5. Modify a disposable group and verify effective permissions. Determine who may
   author the source group and whether trusted admin mapping is intentional.
   Group names or role attributes alone do not prove privilege escalation.
6. Deactivate/remove the test identity. Check application login, sessions, PATs
   and delegated access against the documented offboarding policy. SCIM active=false
   does not, by itself, define every application's session-revocation semantics.

Read [operation cases](references/operations.md) for patch paths, concurrency and
identity-reuse counterchecks. Use `hunt-authorization-lifecycle` when available
for the application permission matrix; this skill covers provisioning semantics.

## Evidence and cleanup

Record sanitized provider/tenant labels, resource ID, baseline, controlled
variation, individual operation results, authoritative account/group state and
effective application access. Show a concrete unauthorized operation with allowed
and denied controls. Distinguish weak configuration from a caller crossing a
boundary it was not granted.

Remove only disposable users/groups and restore their mapping. Do not reactivate
real disabled users, rotate production provisioning secrets, or let cleanup
trigger notifications/provisioning outside the authorized test population.

## Local regression lab

Run `python scripts/local_lab.py`. Offline cases exercise tenant-scoped resources,
external identifier collisions, atomic rejection of a forbidden patch, trusted
role mapping and deactivation. No identity provider connection is required.

Sources: [SCIM protocol, RFC 7644](https://www.rfc-editor.org/rfc/rfc7644.html),
[SCIM core schema, RFC 7643](https://www.rfc-editor.org/rfc/rfc7643.html).
