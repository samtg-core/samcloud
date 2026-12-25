'use client';

import { useCallback, useRef, useState } from 'react';
import type { KeyboardEvent, PointerEvent } from 'react';

/**
 * Drag to reorder one list of siblings (#1183).
 *
 * Pointer events, not HTML5 drag and drop: that one never fires for a finger.
 * The handle carries `touch-action: none`, so a drag that starts on it moves
 * the row and a touch anywhere else on the row still scrolls the page. The
 * handle is a button, so the arrow keys move a row too.
 *
 * The list owns its rows: give each row `rowRef(id)`, put `handleProps(id)` on
 * its handle, and draw a marker where `dropIndex` says the row would land
 * (an index into `ids`, or `ids.length` for the end).
 */
export function useReorder(ids: number[], onCommit: (order: number[]) => void) {
  const rows = useRef(new Map<number, HTMLElement>());
  const [dragId, setDragId] = useState<number | null>(null);
  const [dropIndex, setDropIndex] = useState<number | null>(null);

  const rowRef = useCallback((id: number) => (el: HTMLElement | null) => {
    if (el) rows.current.set(id, el); else rows.current.delete(id);
  }, []);

  // Where a row dropped at height y would land: before the first row whose
  // middle is below the pointer.
  const indexAt = (y: number): number => {
    let i = 0;
    for (const id of ids) {
      const el = rows.current.get(id);
      if (!el) continue;
      const r = el.getBoundingClientRect();
      if (y < r.top + r.height / 2) break;
      i += 1;
    }
    return i;
  };

  const moved = (id: number, to: number): number[] | null => {
    const from = ids.indexOf(id);
    if (from < 0) return null;
    const at = to > from ? to - 1 : to;
    if (at === from) return null;
    const next = ids.filter(x => x !== id);
    next.splice(at, 0, id);
    return next;
  };

  const stop = () => { setDragId(null); setDropIndex(null); };

  const handleProps = (id: number) => ({
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.currentTarget.setPointerCapture(e.pointerId);
      setDragId(id);
      setDropIndex(ids.indexOf(id));
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      if (dragId !== id) return;
      setDropIndex(indexAt(e.clientY));
      // Near the top or bottom edge, bring more of the list into reach.
      if (e.clientY < 72) window.scrollBy(0, -14);
      else if (e.clientY > window.innerHeight - 72) window.scrollBy(0, 14);
    },
    onPointerUp: (e: PointerEvent<HTMLElement>) => {
      if (dragId !== id) return;
      const next = moved(id, indexAt(e.clientY));
      stop();
      if (next) onCommit(next);
    },
    onPointerCancel: stop,
    onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
      if (e.key === 'Escape') { stop(); return; }
      if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
      e.preventDefault();
      const from = ids.indexOf(id);
      const target = from + (e.key === 'ArrowUp' ? -1 : 1);
      if (from < 0 || target < 0 || target >= ids.length) return;
      const next = moved(id, e.key === 'ArrowUp' ? target : target + 1);
      if (next) onCommit(next);
    },
  });

  // The marker is only worth drawing where the row would actually move.
  const from = dragId == null ? -1 : ids.indexOf(dragId);
  const marker = dropIndex != null && dropIndex !== from && dropIndex !== from + 1 ? dropIndex : null;

  return { rowRef, handleProps, dragId, dropIndex: marker };
}
