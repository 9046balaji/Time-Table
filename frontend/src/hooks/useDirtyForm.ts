'use client';

import { Dispatch, SetStateAction, useCallback, useEffect, useId, useState } from 'react';

const dirtyEditors = new Set<string>();
const pendingEditors = new Set<string>();
const handledNavigationEvents = new WeakSet<Event>();

export function confirmDiscardMasterChanges(): boolean {
  if (pendingEditors.size > 0) return false;
  return dirtyEditors.size === 0 || window.confirm('Discard unsaved master-data changes before leaving this editor?');
}

export function usePendingMasterMutation(pending: boolean) {
  const id = useId();
  useEffect(() => {
    if (pending) pendingEditors.add(id); else pendingEditors.delete(id);
    return () => { pendingEditors.delete(id); };
  }, [pending, id]);
  useUnsavedMasterChanges(pending);
}

export function useUnsavedMasterChanges(dirty: boolean) {
  const id = useId();
  useEffect(() => {
    if (dirty) dirtyEditors.add(id); else dirtyEditors.delete(id);
    const warn = (event: BeforeUnloadEvent) => { if (dirty) { event.preventDefault(); event.returnValue = ''; } };
    const guardLink = (event: MouseEvent) => {
      if (!dirtyEditors.size || handledNavigationEvents.has(event) || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const anchor = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('a[href]') : null;
      if (!anchor || anchor.target === '_blank') return;
      const target = new URL(anchor.href, window.location.href);
      if (target.origin !== window.location.origin || target.pathname === window.location.pathname && target.search === window.location.search) return;
      handledNavigationEvents.add(event);
      if (!confirmDiscardMasterChanges()) { event.preventDefault(); event.stopPropagation(); }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', guardLink, true);
    return () => { dirtyEditors.delete(id); window.removeEventListener('beforeunload', warn); document.removeEventListener('click', guardLink, true); };
  }, [dirty, id]);
}

export function useDirtyForm<T>(initial: T, active = true): [T, Dispatch<SetStateAction<T>>, Dispatch<SetStateAction<T>>, boolean] {
  const [value, setValue] = useState(initial);
  const [baseline, setBaseline] = useState(initial);
  const reset = useCallback((next: SetStateAction<T>) => { setValue(next); setBaseline(next); }, []);
  const dirty = JSON.stringify(value) !== JSON.stringify(baseline);
  useUnsavedMasterChanges(dirty && active);
  return [value, setValue, reset, dirty];
}
