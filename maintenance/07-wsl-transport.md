# 7. Windows–WSL relay, ports and sleep/resume

Owner: `app/cli/relay.py`, `relay_owner.py`, `tunnel.py`, `wsl.py`, `control.py`,
`deepbridge_windows.py`, `deepbridge.py`; `app/api/middleware.py`.

Symptoms: connection refused, UI up but target tools fail, a gateway that appears
busy forever, disconnected streaming, failure after sleep/resume.

1. Run `deepbridge --doctor 7` in the same WSL distro/user. Default relay is 8002,
   Windows API 8001, Harness UI 3081. Custom installations must pass their ports.
2. `busy` differs from `not_ready`. A ready check can return 503 while all workers
   are leased. Never treat that alone as a crashed browser or reset its profile.
3. `local_key_rejected` belongs to area 10. `transport_unreachable` requires
   checking the owned gateway and relay separately with `deepbridge --status`
   and Windows `python seekbridge.py --status`. A tool's 503 may still be a
   specific scope/policy rejection; inspect its typed error rather than guessing.
4. Resume using the normal launcher after sleep. Owned control sockets and
   instance IDs verify process ownership. Never kill a saved PID or whichever
   process happens to hold a port. Do not disable host firewall rules broadly.
   The Windows helper changes to its installation directory before dispatch;
   project-local `.env` files must never supply gateway updater credentials.
5. Preserve an uncertain dispatched prompt/action receipt across reconnects.
   Network recovery is bounded before Send; after uncertain Send inspect the
   existing response. A proxy retry must not duplicate model or target actions.
6. Run `deepbridge --self-test 7`. Test disconnect during request admission,
   queueing, streaming and finalization, cancellation, stale ownership and relay
   restart. Use loopback fixtures, not the user's actual network connection.

Success: responsive readiness, bounded socket waits, no stranded leases/jobs,
correct ownership and no replay caused by a broken response stream.
