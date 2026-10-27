export default String.raw`
/* Shared, scoped presentation for DeepBridge-owned Settings sections. */
.db-settings {
  --db-text: var(--dsw-alias-label-primary, #f2f2f3);
  --db-muted: var(--dsw-alias-label-secondary, #a3a3a8);
  --db-line: color-mix(in srgb, var(--db-text) 12%, transparent);
  --db-surface: color-mix(in srgb, var(--db-text) 3%, transparent);
  --db-hover: color-mix(in srgb, var(--db-text) 7%, transparent);
  --db-bg: var(--dsw-alias-bg-layer-1, #272729);
  --db-danger: var(--dsw-alias-state-error-primary, #e77d7d);
  color: var(--db-text); font: inherit; font-size: 14px; line-height: 1.55;
  min-width: 0; padding: 6px 0 0; overflow-wrap: anywhere;
}
.db-settings *, .db-settings *::before, .db-settings *::after { box-sizing: border-box; }
.db-settings .db-heading { margin: 0 0 26px; }
.db-settings h2 { font-size: 25px; font-weight: 600; letter-spacing: -.55px; line-height: 1.3; margin: 0 0 8px; }
.db-settings h3 { font-size: 14px; font-weight: 600; margin: 26px 0 12px; line-height: 1.5; }
.db-settings p { margin: 6px 0 14px; }
.db-settings small, .db-settings .db-muted { color: var(--db-muted); font-size: 12px; }
.db-settings .db-heading p { font-size: 13px; margin: 0; max-width: 68ch; }
.db-settings .db-icon { width: 18px; height: 18px; flex: none; vertical-align: middle; }
.db-settings .db-actions, .db-settings .db-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin: 16px 0; }
.db-settings .db-toolbar > .db-field { flex: 1; min-width: min(240px, 100%); margin: 0; }
.db-settings .db-toolbar > small { margin-left: auto; }
.db-settings .db-toolbar > .db-button { align-self: flex-end; }
.db-settings .db-button {
  appearance: none; display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  min-height: 38px; padding: 8px 15px; border: 1px solid var(--db-line); border-radius: 9px;
  background: transparent; color: var(--db-text); font: inherit; font-size: 13px; font-weight: 500;
  line-height: 1.45; cursor: pointer; text-align: center; white-space: normal;
  transition: background .15s, border-color .15s; flex: none;
}
.db-settings .db-button:hover:not(:disabled) { background: var(--db-hover); border-color: color-mix(in srgb, var(--db-text) 28%, transparent); }
.db-settings .db-button[data-tone=primary] { color: var(--db-bg); background: var(--db-text); border-color: var(--db-text); }
.db-settings .db-button[data-tone=primary]:hover:not(:disabled) { background: color-mix(in srgb, var(--db-text) 88%, var(--db-bg)); }
.db-settings .db-button[data-tone=danger] { background: color-mix(in srgb, var(--db-danger) 12%, transparent); border-color: color-mix(in srgb, var(--db-danger) 35%, transparent); color: var(--db-danger); }
.db-settings .db-button[data-tone=danger]:hover:not(:disabled) { background: color-mix(in srgb, var(--db-danger) 20%, transparent); }
.db-settings .db-button:disabled { opacity: .42; cursor: not-allowed; }
.db-settings :is(button, input, select, textarea, summary):focus-visible { outline: 2px solid var(--db-text); outline-offset: 3px; }
.db-settings .db-tabs { display: flex; gap: 4px; padding: 4px; border: 1px solid var(--db-line); border-radius: 11px; width: fit-content; margin: 0 0 24px; background: var(--db-surface); }
.db-settings .db-tabs .db-button { border-color: transparent; min-width: 90px; min-height: 34px; padding: 6px 16px; color: var(--db-muted); }
.db-settings .db-tabs [aria-selected=true] { color: var(--db-text); background: var(--db-hover); }
.db-settings .db-row { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 16px 0; border-bottom: 1px solid var(--db-line); }
.db-settings .db-row > div { min-width: 0; }
.db-settings .db-row > .db-row-body { flex: 1; }
.db-settings .db-row strong { font-size: 14px; font-weight: 500; }
.db-settings .db-row p { margin: 5px 0; font-size: 13px; }
.db-settings .db-row .db-actions { margin: 0; }
.db-settings .db-metrics { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); border: 1px solid var(--db-line); border-radius: 12px; margin: 20px 0; overflow: hidden; background: var(--db-surface); }
.db-settings .db-metric { padding: 18px 20px; border-bottom: 1px solid var(--db-line); }
.db-settings .db-metric:nth-child(odd) { border-right: 1px solid var(--db-line); }
.db-settings .db-metric:nth-last-child(-n+2) { border-bottom: 0; }
.db-settings .db-metric strong { display: block; font-size: 23px; line-height: 1.25; font-weight: 550; letter-spacing: -.4px; margin-bottom: 5px; }
.db-settings .db-status { display: flex; gap: 10px; align-items: flex-start; padding: 12px 14px; border: 1px solid var(--db-line); border-radius: 10px; background: var(--db-surface); font-size: 13px; margin: 12px 0; }
.db-settings .db-status > .db-icon { width: 16px; height: 16px; margin-top: 2px; }
.db-settings .db-status[role=alert] { color: var(--db-danger); border-color: color-mix(in srgb, var(--db-danger) 25%, transparent); }
.db-settings .db-protected { display: flex; gap: 8px; align-items: center; font-size: 12px; color: var(--db-muted); margin: -10px 0 24px; }
.db-settings .db-protected .db-icon { color: var(--db-text); width: 17px; height: 17px; }
.db-settings .db-surface { border: 1px solid var(--db-line); border-radius: 12px; padding: 18px; background: var(--db-surface); margin: 20px 0; }
.db-settings .db-surface > h3:first-child { margin-top: 0; }
.db-settings .db-surface > p { color: var(--db-muted); font-size: 13px; }
.db-settings .db-surface > :last-child { margin-bottom: 0; }
.db-settings details { margin: 12px 0; padding: 12px 0; font-size: 12px; border-top: 1px solid var(--db-line); }
.db-settings summary { display: list-item; cursor: pointer; color: var(--db-muted); padding: 2px 0; }
.db-settings details[open] > summary { color: var(--db-text); margin-bottom: 14px; }
.db-settings details p { font-size: 12px; color: var(--db-muted); }
.db-settings code, .db-settings pre { font-family: ui-monospace, Consolas, monospace; font-size: 11px; white-space: pre-wrap; overflow-wrap: anywhere; max-width: 100%; }
.db-settings pre { background: var(--db-surface); border: 1px solid var(--db-line); border-radius: 8px; padding: 14px; max-height: 260px; overflow: auto; }
.db-settings .db-field { display: flex; flex-direction: column; gap: 7px; font-size: 12px; margin: 14px 0; color: var(--db-muted); min-width: 0; }
.db-settings .db-check { display: flex; flex-direction: row; align-items: flex-start; gap: 10px; color: var(--db-text); font-size: 13px; cursor: pointer; }
.db-settings input[type=checkbox] { width: 17px; height: 17px; margin: 2px 0 0; accent-color: var(--db-text); flex: none; cursor: pointer; }
.db-settings :is(input:not([type=checkbox]), select, textarea) { appearance: auto; width: 100%; min-width: 0; max-width: 100%; color: var(--db-text); background: var(--db-surface); font: inherit; font-size: 13px; border: 1px solid var(--db-line); border-radius: 9px; padding: 10px 12px; min-height: 40px; }
.db-settings select option { background: var(--db-bg); color: var(--db-text); }
.db-settings input::placeholder, .db-settings textarea::placeholder { color: var(--db-muted); opacity: .8; }
.db-settings textarea { min-height: 96px; resize: vertical; }
.db-settings .db-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 0 18px; }
.db-settings .db-empty { padding: 28px 16px; text-align: center; color: var(--db-muted); font-size: 13px; border: 1px dashed var(--db-line); border-radius: 10px; margin: 16px 0; }
.db-settings .db-badge { display: inline-block; padding: 3px 8px; border: 1px solid var(--db-line); border-radius: 6px; color: var(--db-muted); background: var(--db-surface); font-size: 11px; white-space: nowrap; }
.db-settings .db-footer { position: sticky; bottom: -16px; z-index: 2; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 14px; border-top: 1px solid var(--db-line); margin-top: 24px; padding: 18px 0; background: var(--db-bg); }
.db-settings .db-footer .db-actions { margin: 0; margin-left: auto; }
.db-settings .db-footer-summary { font-size: 13px; min-width: min(240px,100%); flex: 1; }
.db-settings .db-footer-summary .db-field { margin: 0 0 6px; }
.db-settings .db-footer-summary small { display: block; margin-top: 2px; }
.db-settings .db-list-heading { display: flex; justify-content: space-between; gap: 12px; color: var(--db-muted); font-size: 10px; letter-spacing: .6px; text-transform: uppercase; padding: 9px 14px; border-bottom: 1px solid var(--db-line); }
.db-settings .db-chat { display: flex; align-items: center; gap: 14px; padding: 12px 14px; margin: 0; cursor: pointer; border-bottom: 1px solid var(--db-line); border-radius: 5px; }
.db-settings .db-chat:hover { background: var(--db-surface); }
.db-settings .db-chat[data-selected=true] { background: var(--db-hover); }
.db-settings .db-chat-main { display: flex; flex: 1; flex-direction: column; gap: 4px; min-width: 0; }
.db-settings .db-chat strong { font-weight: 500; font-size: 14px; }
.db-settings .db-chat small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.db-settings .db-chat-size { font-size: 12px; color: var(--db-muted); white-space: nowrap; }
.db-settings .db-file { padding: 10px 0; border-bottom: 1px solid var(--db-line); font-size: 12px; }
.db-settings .db-hint { font-size: 12px; color: var(--db-muted); margin: 18px 0; }
@media(min-width:1000px) { [role=dialog]:has(.db-settings) { width: min(1180px, calc(100vw - 48px)); max-width: calc(100vw - 48px); height: min(900px, calc(100dvh - 48px)); max-height: calc(100dvh - 48px); } }
@media(max-width:700px) {
  .db-settings h2 { font-size: 22px; }
  .db-settings .db-grid { grid-template-columns: 1fr; }
  .db-settings .db-row { flex-wrap: wrap; gap: 12px; }
  .db-settings .db-row > .db-row-body { flex-basis: 100%; }
  .db-settings .db-footer { position: static; }
  .db-settings .db-tabs .db-button { min-width: 0; padding: 6px 12px; }
  .db-settings .db-chat { padding: 13px 4px; gap: 10px; }
}
@media(prefers-reduced-motion:reduce) { .db-settings * { transition: none !important; } }
`;
