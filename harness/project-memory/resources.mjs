// Weak agent ownership and bounded SQLite owners. Leases survive await points.
export class AgentRegistry {
  constructor(limit = 256) {
    this.limit = limit; this.entries = new Map();
    this.finalizer = new FinalizationRegistry(({id, ref}) => {
      if (this.entries.get(id) === ref) this.entries.delete(id);
    });
  }
  get size() { this.prune(); return this.entries.size; }
  prune() { for (const [id, ref] of this.entries) if (!ref.deref()) this.delete(id); }
  get(id) { const value = this.entries.get(id)?.deref(); if (!value) this.delete(id); return value; }
  set(id, value) {
    this.prune();
    if (!this.entries.has(id) && this.entries.size >= this.limit)
      throw new Error('Active project-agent capacity reached; finish existing work first.');
    this.delete(id);
    const ref = new WeakRef(value); this.entries.set(id, ref);
    this.finalizer.register(value, {id, ref}, ref);
  }
  delete(id) {
    const ref = this.entries.get(id); if (ref) this.finalizer.unregister(ref);
    this.entries.delete(id);
  }
  clear() { for (const id of this.entries.keys()) this.delete(id); }
}

export class BoundedMap extends Map {
  constructor(limit = 256) { super(); this.limit = limit; }
  set(key, value) {
    this.delete(key); super.set(key, value);
    while (this.size > this.limit) this.delete(this.keys().next().value);
    return this;
  }
}

export class StoreOwners {
  constructor(limit = 16) { this.limit = limit; this.entries = new Map(); this.disposed = false; }
  get(key, create) {
    if (this.disposed) throw new Error('Project storage is disposed.');
    let entry = this.entries.get(key);
    if (!entry) {
      if (this.entries.size >= this.limit) {
        const idle = [...this.entries].find(([, value]) => !value.leases);
        if (!idle) throw new Error('Project storage capacity is busy; retry after active work finishes.');
        idle[1].value.close(); this.entries.delete(idle[0]);
      }
      entry = {value: create(), leases: 0};
    }
    this.entries.delete(key); this.entries.set(key, entry);
    return entry.value;
  }
  lease(key, create) {
    const value = this.get(key, create), entry = this.entries.get(key);
    entry.leases++;
    let released = false;
    return {value, release: () => {
      if (released) return; released = true; entry.leases--;
      if (this.disposed && !entry.leases) { value.close(); this.entries.delete(key); }
    }};
  }
  close() {
    this.disposed = true;
    for (const [key, entry] of this.entries) if (!entry.leases) {
      entry.value.close(); this.entries.delete(key);
    }
  }
}
