import SessionProjectionCache from '@deepseek-ai/dsh-session-projection-cache';

// Late cold-read and disposal checkpoints must not resurrect a retired cache.
export default class CleanupProjectionCache extends SessionProjectionCache {
  async put(id,...args) {
    if(this.ctx.get('sessionPersistence')?.cleanupBlocked?.has(id))return;
    return super.put(id,...args);
  }
}
