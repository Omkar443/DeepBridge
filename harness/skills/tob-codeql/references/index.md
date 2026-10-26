# tob-codeql: topic and resource index

Read only the parts needed for the current hypothesis. Parts preserve exact source
bytes and can continue a paragraph/code block. Read an adjacent part when needed.

## Source sections

- [CodeQL Analysis / Essential Principles / Each Bash call is a fresh shell / Output Directory](source/part-001.md) (11361 characters)
- [Workflow Selection / Building unattended / Auto-Detection Logic / Database Selection Prompt](source/part-002.md) (7109 characters)

## Original resource paths mapped to retained files

Original relative references resolve through this mapping, not a removed
checkout. Helpers are preserved as reference data; they are not installed
tools. Linked skill names need their Harness catalog names, not /plugin commands.

- `plugins/static-analysis/skills/codeql/agents/openai.yaml` → [openai-328addfb.yaml](resources/openai-328addfb.yaml)
- `plugins/static-analysis/skills/codeql/references/build-fixes.md` → [build-fixes-a1840558.md](resources/build-fixes-a1840558.md)
- `plugins/static-analysis/skills/codeql/references/diagnostic-query-templates.md` → [diagnostic-query-templates-4f35d953.md](resources/diagnostic-query-templates-4f35d953.md)
- `plugins/static-analysis/skills/codeql/references/extension-yaml-format.md` → [extension-yaml-format-ce80ff13.md](resources/extension-yaml-format-ce80ff13.md)
- `plugins/static-analysis/skills/codeql/references/important-only-suite.md` → [important-only-suite-df8b2689.md](resources/important-only-suite-df8b2689.md)
- `plugins/static-analysis/skills/codeql/references/language-details.md` → [language-details-e5afffdc.md](resources/language-details-e5afffdc.md)
- `plugins/static-analysis/skills/codeql/references/macos-arm64e-workaround.md` → [macos-arm64e-workaround-e3e8e63d.md](resources/macos-arm64e-workaround-e3e8e63d.md)
- `plugins/static-analysis/skills/codeql/references/performance-tuning.md` → [performance-tuning-d3de22de.md](resources/performance-tuning-d3de22de.md)
- `plugins/static-analysis/skills/codeql/references/quality-assessment.md` → [quality-assessment-2b2ca255.md](resources/quality-assessment-2b2ca255.md)
- `plugins/static-analysis/skills/codeql/references/ruleset-catalog.md` → [ruleset-catalog-e757558d.md](resources/ruleset-catalog-e757558d.md)
- `plugins/static-analysis/skills/codeql/references/run-all-suite.md` → [run-all-suite-6f097bb0.md](resources/run-all-suite-6f097bb0.md)
- `plugins/static-analysis/skills/codeql/references/sarif-processing.md` → [sarif-processing-90897d62.md](resources/sarif-processing-90897d62.md)
- `plugins/static-analysis/skills/codeql/references/threat-models.md` → [threat-models-b329a196.md](resources/threat-models-b329a196.md)
- `plugins/static-analysis/skills/codeql/scripts/build_log.sh` → [build_log-5ff0d820.sh](resources/build_log-5ff0d820.sh)
- `plugins/static-analysis/skills/codeql/scripts/check_db_quality.py` → [check_db_quality-d776a82d.py](resources/check_db_quality-d776a82d.py)
- `plugins/static-analysis/skills/codeql/scripts/find_databases.sh` → [find_databases-7ffb3aa6.sh](resources/find_databases-7ffb3aa6.sh)
- `plugins/static-analysis/skills/codeql/scripts/generate_suite.sh` → [generate_suite-21cd5600.sh](resources/generate_suite-21cd5600.sh)
- `plugins/static-analysis/skills/codeql/scripts/pyproject.toml` → [pyproject-3b9ec62c.toml](resources/pyproject-3b9ec62c.toml)
- `plugins/static-analysis/skills/codeql/scripts/test_build_log.py` → [test_build_log-414d8d0d.py](resources/test_build_log-414d8d0d.py)
- `plugins/static-analysis/skills/codeql/scripts/test_build_mode_claims.py` → [test_build_mode_claims-01e374c4.py](resources/test_build_mode_claims-01e374c4.py)
- `plugins/static-analysis/skills/codeql/scripts/test_check_db_quality.py` → [test_check_db_quality-dba679df.py](resources/test_check_db_quality-dba679df.py)
- `plugins/static-analysis/skills/codeql/scripts/test_find_databases.py` → [test_find_databases-2c151f45.py](resources/test_find_databases-2c151f45.py)
- `plugins/static-analysis/skills/codeql/scripts/test_generation_scripts.py` → [test_generation_scripts-6d6a6c1c.py](resources/test_generation_scripts-6d6a6c1c.py)
- `plugins/static-analysis/skills/codeql/scripts/test_script_flags.py` → [test_script_flags-5a280b90.py](resources/test_script_flags-5a280b90.py)
- `plugins/static-analysis/skills/codeql/scripts/test_section_pointers.py` → [test_section_pointers-54a15391.py](resources/test_section_pointers-54a15391.py)
- `plugins/static-analysis/skills/codeql/scripts/test_shell_blocks.py` → [test_shell_blocks-29bcbe87.py](resources/test_shell_blocks-29bcbe87.py)
- `plugins/static-analysis/skills/codeql/scripts/test_suite_templates.py` → [test_suite_templates-bcddc22d.py](resources/test_suite_templates-bcddc22d.py)
- `plugins/static-analysis/skills/codeql/scripts/test_verify_query_suite.py` → [test_verify_query_suite-83f183c0.py](resources/test_verify_query_suite-83f183c0.py)
- `plugins/static-analysis/skills/codeql/scripts/verify_query_suite.py` → [verify_query_suite-f4e81d4d.py](resources/verify_query_suite-f4e81d4d.py)
- `plugins/static-analysis/skills/codeql/workflows/build-database.md` → [build-database-704b4162.md](resources/build-database-704b4162.md)
- `plugins/static-analysis/skills/codeql/workflows/create-data-extensions.md` → [create-data-extensions-1ff43a5e.md](resources/create-data-extensions-1ff43a5e.md)
- `plugins/static-analysis/skills/codeql/workflows/run-analysis.md` → [run-analysis-21b25a4b.md](resources/run-analysis-21b25a4b.md)


## Harness catalog names for this source

- `audit-context-building` → `tob-audit-context-building`
- `differential-review` → `tob-differential-review`
- `variant-analysis` → `tob-variant-analysis`
- `fp-check` → `tob-fp-check`
- `property-based-testing` → `tob-property-based-testing`
- `sharp-edges` → `tob-sharp-edges`
- `post-patch-validation` → `tob-post-patch-validation`
- `codeql` → `tob-codeql`
- `semgrep` → `tob-semgrep`
- `sarif-parsing` → `tob-sarif-parsing`
- `harness-writing` → `tob-harness-writing`
- `coverage-analysis` → `tob-coverage-analysis`
