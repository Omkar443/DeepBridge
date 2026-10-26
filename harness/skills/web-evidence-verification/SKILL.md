---
name: web-evidence-verification
description: Validate web-audit hypotheses with positive controls, independent rechecks, counterevidence and reproducible impact. Does not turn scanner signals into findings.
metadata:
  domain: web
---

Read the selected recipe and the original evidence before testing again. A response anomaly, reflection, header, search hit, status code or version is a hypothesis. Validate the specific boundary and meaningful impact.

The built-in private-object verifier rechecks account subjects and owner/private proof, independently requests the same object as the nonowner, and compares a missing-route control before using the existing finding gate. A transient leak, identical shell, public object or incomplete capture cannot satisfy that verifier.

Use `triage-validation` before reporting and `report-writing` for the actual report. Browser-dependent XSS/CORS/CSRF/DOM/framing claims require real browser evidence and corresponding native skills; HTTP reflection/header probes alone cannot certify them. Existing `target_browser finding/recheck` contracts still apply to guided findings.

For a guided task, call `web_audit assess` with task_id, its current revision, status, evidence_ids and an assessment object containing concrete invariant, test, control, observed and counterevidence. Reviewed work needs fresh complete test/control evidence tied to the route. Automatic built-in tests and uncertain tasks cannot be manually marked complete. Record actual impact and reproduction separately from speculation.
