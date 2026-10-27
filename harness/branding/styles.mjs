export default String.raw`
.db-product-name{font-family:var(--dsw-font-family,Inter,'Segoe UI',sans-serif);font-size:18px;font-weight:600;letter-spacing:-.35px;line-height:24px;white-space:nowrap}
.db-bridge-mark{display:block;flex:none;color:var(--dsw-alias-label-primary);overflow:visible}
button:has(.db-product-name){overflow:visible}
span:has(>.db-product-name){letter-spacing:0;overflow:visible}
span:has(>[data-slot="conversation.hero.brand.mark"]){display:block!important;width:auto!important;height:auto!important;cursor:default;animation:none!important}
div:has(>span>[data-slot="conversation.hero.brand.mark"]){display:flex;justify-content:center;align-items:center;width:100%;margin:0}
span:has(>[data-slot="conversation.hero.brand.mark"])~span{display:none!important}
.db-hero-brand{display:flex;flex-direction:column;align-items:center;text-align:center;width:100%;color:var(--dsw-alias-label-primary);font-family:var(--dsw-font-family,Inter,'Segoe UI',sans-serif)}
.db-hero-title{display:block;font-size:42px;font-weight:600;letter-spacing:-.7px;line-height:1.25;margin-top:24px}
.db-hero-tagline{display:block;font-size:18px;font-weight:400;letter-spacing:0;line-height:1.55;color:var(--dsw-alias-label-secondary);margin-top:14px}
[data-phase=hero]:has(.db-hero-brand){--dsh-composer-card-max-width:850px}
[data-phase=hero] [data-composer-seat]>div{gap:20px}
[data-phase=hero] [data-composer-seat]::after{content:'Review generated changes before applying them.';display:block;text-align:center;color:var(--dsw-alias-label-secondary);font-size:12px;font-weight:400;margin:18px 16px 0}
.db-brand-credit{display:block;color:var(--dsw-alias-label-tertiary,var(--dsw-alias-label-secondary));font-family:var(--dsw-font-family,Inter,'Segoe UI',sans-serif);font-size:11px;line-height:1.5;padding:10px 8px;white-space:normal}
@media(max-width:700px){.db-hero-title{font-size:28px}.db-hero-tagline{font-size:14px}.db-hero-brand>.db-bridge-mark{width:72px;height:60px}}
@media(prefers-reduced-motion:reduce){.db-hero-brand *{animation:none!important;transition:none!important}}
`;
