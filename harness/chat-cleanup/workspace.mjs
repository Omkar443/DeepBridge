// Pinned SDK extension: keep durable accounting and its in-memory index consistent.
import WorkspaceRegistry from '@deepseek-ai/dsh-workspace';

export default class CleanupWorkspaceRegistry extends WorkspaceRegistry {
  retireSessions(ids) {
    const selected=new Set(ids);
    return this.enqueueOperation(async()=>{
      for(const workspace of this.list())for(const id of ids)await workspace.detachSession(id);
      await this.setState({...this.requireState(),
        archivedSessionIds:this.archivedSessionIds.filter(id=>!selected.has(id))});
      for(const id of ids){this.headers.delete(id);this.sessionPaths.delete(id);this.invalidSessionPaths.delete(id);}
    });
  }
}
