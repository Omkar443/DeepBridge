`chromium-seccomp.json` is Playwright's official profile from the pinned release:
https://github.com/microsoft/playwright/blob/v1.63.0/utils/docker/seccomp_profile.json

It extends Docker's default syscall allowlist to permit Chromium user namespaces.
Chromium runs as uid 1000 with its sandbox enabled. Host kernel/AppArmor policies
must permit unprivileged user namespaces. Do not work around startup errors by
disabling Chromium's sandbox or running a privileged container.

The source profile is distributed by Microsoft under the Playwright Apache-2.0 license.
