'use client';

import { useEffect, useRef } from 'react';

export interface FocusTrapOptions {
  isOpen: boolean;
  onClose?: () => void;
  initialFocusRef?: React.RefObject<HTMLElement | null>;
  lockScroll?: boolean;
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

function getVisibleFocusableElements(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter((element) => {
    let current: HTMLElement | null = element;
    while (current && container.contains(current)) {
      if (current.hidden || current.getAttribute('aria-hidden') === 'true') return false;
      const style = window.getComputedStyle(current);
      if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse') {
        return false;
      }
      current = current.parentElement;
    }
    return true;
  });
}

/**
 * Accessible Focus Trap Hook
 *
 * Implements WCAG 2.1 AA keyboard focus trapping, Escape key dismissal,
 * body scroll locking, and previous focus restoration on exit.
 */
export function useFocusTrap<T extends HTMLElement = HTMLDivElement>(
  optionsOrIsOpen: boolean | FocusTrapOptions,
  legacyOnClose?: () => void,
  legacyInitialFocusRef?: React.RefObject<HTMLElement | null>
): React.RefObject<T | null> {
  const options: FocusTrapOptions =
    typeof optionsOrIsOpen === 'boolean'
      ? {
          isOpen: optionsOrIsOpen,
          onClose: legacyOnClose,
          initialFocusRef: legacyInitialFocusRef,
          lockScroll: true,
        }
      : {
          lockScroll: true,
          ...optionsOrIsOpen,
        };

  const { isOpen, onClose, initialFocusRef, lockScroll = true } = options;

  const containerRef = useRef<T>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => { onCloseRef.current = onClose; }, [onClose]);

  useEffect(() => {
    if (!isOpen) return;

    // 1. Capture previously focused element to restore later
    if (typeof document !== 'undefined') {
      previousFocusRef.current = document.activeElement as HTMLElement | null;
    }

    // 2. Lock body scroll
    let originalOverflow = '';
    if (lockScroll && typeof document !== 'undefined') {
      originalOverflow = document.body.style.overflow;
      document.body.style.overflow = 'hidden';
    }

    // 3. Set initial focus
    const focusTimer = setTimeout(() => {
      // A fast keyboard/pointer interaction may already have placed focus.
      // Never steal it after the user has begun working inside the dialog.
      if (containerRef.current?.contains(document.activeElement)) return;
      if (initialFocusRef?.current) {
        initialFocusRef.current.focus();
      } else if (containerRef.current) {
        const focusableElements = getVisibleFocusableElements(containerRef.current);
        if (focusableElements.length > 0) {
          focusableElements[0].focus();
        } else {
          containerRef.current.focus();
        }
      }
    }, 50);

    // 4. Trap Tab and listen for Escape key
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!containerRef.current) return;

      if (e.key === 'Escape') {
        if (onCloseRef.current) {
          e.preventDefault();
          e.stopPropagation();
          onCloseRef.current();
        }
        return;
      }

      if (e.key === 'Tab') {
        const focusableElements = getVisibleFocusableElements(containerRef.current);

        if (focusableElements.length === 0) {
          e.preventDefault();
          return;
        }

        const firstElement = focusableElements[0];
        const lastElement = focusableElements[focusableElements.length - 1];

        if (e.shiftKey) {
          // Shift + Tab: if on first element or activeElement is outside, cycle to last
          if (
            document.activeElement === firstElement ||
            !containerRef.current.contains(document.activeElement)
          ) {
            e.preventDefault();
            lastElement.focus();
          }
        } else {
          // Tab: if on last element or activeElement is outside, cycle to first
          if (
            document.activeElement === lastElement ||
            !containerRef.current.contains(document.activeElement)
          ) {
            e.preventDefault();
            firstElement.focus();
          }
        }
      }
    };

    document.addEventListener('keydown', handleKeyDown);

    // Cleanup: restore scroll and restore focus
    return () => {
      clearTimeout(focusTimer);
      document.removeEventListener('keydown', handleKeyDown);

      if (lockScroll && typeof document !== 'undefined') {
        document.body.style.overflow = originalOverflow;
      }

      const prev = previousFocusRef.current;
      if (prev && typeof document !== 'undefined' && document.body.contains(prev)) {
        prev.focus();
      }
    };
  }, [isOpen, initialFocusRef, lockScroll]);

  return containerRef;
}
