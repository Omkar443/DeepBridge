# 4. Harness SDK, plugins and presets

Owner: `app/cli/deepbridge.py` (`full_history_presets`, `harness_overlay`),
`app/maintenance/compatibility.py`, `harness/*/index.mjs`.

Symptoms: missing tools/plugins, invalid preset composition, SDK import errors,
or a failure directly after npm updated Harness.

1. Run `deepbridge --doctor 4` in WSL. It reads the package version and known
   preset directory without running/installing Harness. Windows-only diagnosis
   cannot certify the Linux SDK; use WSL for this area.
2. The validated version is centralized in `HARNESS_VERSION`. A newer version
   is unverified, not automatically compatible. Preserve existing profiles,
   authored presets and project archive databases.
3. Restore the pinned SDK using the installation instructions while idle, or
   implement an intentional compatibility update. Do not edit installed SDK
   source or suppress the version/layout guard.
4. Update only owned plugin composition and copied presets. Test actual native
   loading against the proposed SDK; mocked imports alone are insufficient.
5. Run `deepbridge --self-test 4` and WSL `node --test tests/*.test.mjs`.
   Use the offline native Harness checks documented in `VALIDATION.md` when
   changing plugin registration or tool APIs. Those must not call the provider.
6. Activate after managed jobs finish. Check skills, target-browser, search,
   recovery UI and project-memory registration in an isolated workspace.

Success: exact validated version/layout, all owned plugins load, original tools
and project history remain available. Diagnosis never upgrades dependencies.

Native Settings → DeepBridge owns activity traces, staged updates and recovery
receipt inspection. See [OPERATIONS.md](../OPERATIONS.md). Its managed parent
checks jobs for **each** live agent as well as unowned jobs before updating.
Area 4 registers its regression tests. Use the disposable native browser check
for client/server registration and staging/cancellation; never use a user chat
as an update failure fixture.

Seamless cleanup subclasses the pinned agent loop, workspace registry and
projection cache through owned plugins. Do not edit the installed SDK. Run
`node scripts/check_cleanup_lifecycle.mjs /absolute/path/to/dsh/lib/bin.js`
to check setup/creation fences, exact disposal, surviving owners, workspace
indexes and late cache-write refusal, then the disposable browser check to
verify the native PID stays the same and no Reconnecting indicator appears.

Skill readiness, shared budgets, retest reports, offline rehearsal and chat
cleanup have separate native settings sections. Rebuild generated clients with
`scripts/build_operations_ui.mjs` and `build_chat_cleanup_ui.mjs` after presentation
changes. The installed-SDK browser check covers navigation and controls for all sections.

The owned `harness/branding/` plugin fills sidebar and welcome identity slots,
sets the browser product-title suffix and favicon, and uses the SDK's stable
slot anchors for welcome typography. Trajectory, current-mode controls, composer
and session rendering remain native. Rebuild with `scripts/build_branding_ui.mjs`
and run `scripts/check_branding_ui.py` against disposable data after branding
changes. Never rename persisted identifiers or mutate user chat text to rebrand.

Run `node scripts/check_recovery_persistence.mjs /absolute/path/to/dsh/lib/bin.js`
after persistence changes. It uses disposable plain/compressed logs to verify
legacy byte preservation, new-log readability with the stock reader, malformed
recovery refusal and refusal of unrelated unknown required events. The owned
`recovery-ui/persistence.mjs` adapter depends on pinned backend hooks; do not
upgrade the SDK or mutate its global known-event set to suppress a read error.
