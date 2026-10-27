# Operation-specific cases

| Surface | Test distinction | Evidence needed |
|---|---|---|
| Users/Groups resource | Tenant derived from credential versus URL/header/body | Owned other-tenant resource actually read or changed |
| Filter/search | List scoping versus direct-object scoping | Foreign canary returned; count differences alone need context |
| PATCH | Path and valuePath handling, add/replace/remove | Effective persisted change, including authorization of the selected attribute |
| PUT | Replacement defaults and omitted protected properties | Whether omitted values reset a role or owner outside policy |
| Bulk | Per-operation identity and tenant checks, partial failure | Each operation result correlated with resulting resource state |
| Conditional update | Supported ETag/If-Match and stale version | Lost update matters only when it produces a security effect |
| Deactivate/reactivate | Current mapping, sessions and reused identifiers | Effective access under the defined offboarding/reactivation policy |
| SSO/JIT | Issuer/subject/domain linkage, pre-existing invitation | Actual incorrect identity merge or membership, not matching email alone |

SCIM attribute names and comparisons have schema-specific rules. Preserve raw
operation bytes and actual schema declarations when investigating normalization.
Do not assume an application's authorization attributes are writable simply
because the provisioning schema describes them.

Use an owned domain for domain-verification transitions. A recognized email
suffix does not independently prove domain ownership; distinguish verified-domain
enrollment rules from deliberately open user signup.

Reset test group mappings before deletion if downstream sync is asynchronous.
If propagation is pending, record the checkpoint and do not repeatedly issue the
same create/delete against an uncertain result.
