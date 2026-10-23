// Managed wrapper around the installed primary provider; its settings stay editable.
import {Config, DeepSeekSearchProvider, DEEPSEEK_PROVIDER_ID,
  WEB_SEARCH_DEEPSEEK_SETTINGS_NAMESPACE} from '@deepseek-ai/dsh-web-search-deepseek';
import {credentialRef} from '@deepseek-ai/dsh-credentials';
import {launchEnvironmentOf} from '@deepseek-ai/dsh-launch-environment';
import {WebError} from '@deepseek-ai/dsh-web';
import {searchGuard} from './guard.mjs';
export {Config};
export const name = 'deepbridge-search-guard';
export const inject = ['web'];
export function apply(ctx, config = {}) {
  let current = () => config;
  ctx.inject(['settings'], settingsCtx => {
    settingsCtx.settings.installSection(ctx, WEB_SEARCH_DEEPSEEK_SETTINGS_NAMESPACE, Config, config,
      {setSource: source => { current = source; }, onChange: () => {}});
  });
  const project = () => {
    const c = current();
    const ref = credentialRef(c.apiKeyEnv || 'DEEPSEEK_API_KEY');
    const env = launchEnvironmentOf(ctx);
    return {...c, baseURL: c.baseURL ?? env.get('DEEPSEEK_SEARCH_BASE_URL')?.value ?? 'https://api.deepseek.com/anthropic/v1',
      model: c.model ?? 'deepseek-v4-flash', apiVersion: c.apiVersion ?? '2023-06-01',
      maxTokens: c.maxTokens ?? 4096, maxUses: c.maxUses ?? 5,
      resolveApiKey: async () => {
        const credentials = ctx.get('credentials');
        return credentials ? (await credentials.resolve(ref))?.value : env.get(ref)?.value;
      },
      recordRequest: request => ctx.get('agents')?.currentInitiator()?.session.append('web/deepseek-search-llm-request', request)};
  };
  const guard = searchGuard((message, code) => new WebError(message, code));
  ctx.web.registerSearchProvider({id: DEEPSEEK_PROVIDER_ID,
    available: () => new DeepSeekSearchProvider(project).available(),
    search: (request, signal) => guard(project(), snapshot =>
      new DeepSeekSearchProvider(() => snapshot).search(request, signal), signal)});
}
