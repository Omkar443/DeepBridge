# 10. Configuration and local credentials

Owner: `app/config.py`, `app/cli/deepbridge.py` (`api_key`, `http_json`),
`app/cli/launcher.py`, `files.py`, `app/api/middleware.py`.

Symptoms: local HTTP 401, mismatched gateway key, invalid configuration,
wrong port, a UI profile that fails to load, custom overrides ignored.

1. Run `deepbridge --doctor 10`. It reports file/key presence and validation
   status without dumping `.env`, runtime JSON, profile contents or values.
   Use the gateway's interpreter for full configuration validation; stdlib WSL
   correctly reports that Windows runtime validation is still required.
2. Three independent credentials exist: provider website login, local gateway
   bearer key and Harness UI token. Repair only the failing layer. A valid
   website login cannot fix a local bearer mismatch, and vice versa.
3. Check `.env` `LOCAL_API_KEY`, WSL `SEEKBRIDGE_API_KEY` precedence and the
   generated private key file locally. Do not paste values into chat or support
   reports. Restart only idle owned services if intentionally rotating a key;
   regenerate their overlay through the normal launcher.
4. Review `.env.example` and Settings constraints. Blank `UI_SELECTOR_PROFILE`
   means disabled. A selected profile must be bounded schema-1 JSON with known
   selector fields; unknown fields, invalid/oversized/unreadable files fail closed.
   Individual nonempty selector settings override the profile.
5. Run `deepbridge --self-test 10`. Cover unauthorized access, malformed body,
   configuration bounds and atomic private writes. Do not disable authentication
   or open services on a public interface to work around a local config issue.

Success: local authenticated routes accept the configured key, unauthorized
requests fail, startup validates configuration and reports reveal no credentials.
