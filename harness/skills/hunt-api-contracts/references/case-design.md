# Case design and oracles

| Input distinction | Controlled case | Useful observation |
|---|---|---|
| Missing / null / empty | Change one required field | Validation versus defaulting and effective stored value |
| Type or range | Valid boundary, adjacent invalid value | Authorization or business-rule effect, not just status |
| Unknown property | Add owner/role to an otherwise valid owned-object update | Persisted ownership/role change and ability to use it |
| Read-only/write-only | Compare schema annotations with runtime reads/writes | Disclosure or mutation of policy-protected fields |
| Duplicate key/parameter | Preserve exact bytes through the client | Which component uses which occurrence and whether security decisions differ |
| Content type | Same semantic value via two supported formats | Different effective value or enforcement between parser paths |
| Operation sequence | Create owned object, read response ID, use it in another operation | Reachability with realistic preconditions |
| Tenant substitution | Replace only an owned other-tenant object reference | Unauthorized data or persisted effect |

For duplicates, JSON parser behavior is not universally identical; arrays and
duplicate query fields may be legitimate. Demonstrate a decision mismatch and
its consequence. A rejected media type is a negative result, not missing coverage.

Do not equate API error bodies with successful actions. Verify changes using an
independent read or local state assertion. Track asynchronous effects separately.
Minimization must preserve credential context, signed bytes and meaningful races;
removing them can turn a real reproducer into a different request.

For tool-generated runs, save the tool version, seed if supported, selected
operations, bounds, schema hash and replay artifact. Inspect replay artifacts
for credentials before retaining them. Do not infer code coverage from the
number of generated requests or claim complete API coverage from one schema.
