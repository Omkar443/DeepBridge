import {WebError} from '@deepseek-ai/dsh-web';
import {searchProvider} from './client.mjs';
export const name = 'deepbridge-website-search';
export const inject = ['web'];
export function apply(ctx, config) {
  ctx.web.registerSearchProvider(searchProvider(config, () => ctx.get('agents')?.currentInitiator(), WebError));
}
