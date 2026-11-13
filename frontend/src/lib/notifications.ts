/**
 * notifications.ts
 *
 * Client-side notification read state persistence and synchronization.
 * Prevents read notifications from reverting to unread on 30s background polls
 * or page navigation across the VFSTR ACSE Timetable platform.
 */

export const NOTIFICATIONS_READ_KEY = 'vfstr_read_notification_ids';
export const NOTIFICATIONS_READ_EVENT = 'vfstr-notifications-read-change';

export function getReadNotificationIds(): Set<string> {
  if (typeof window === 'undefined') return new Set();
  try {
    const raw = localStorage.getItem(NOTIFICATIONS_READ_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    return new Set(Array.isArray(parsed) ? parsed : []);
  } catch (err) {
    console.warn('[Notifications] Failed to load read notification IDs:', err);
    return new Set();
  }
}

export function markNotificationAsRead(id: string, currentUnreadCount?: number): void {
  if (typeof window === 'undefined') return;
  try {
    const ids = getReadNotificationIds();
    ids.add(id);
    const arr = Array.from(ids).slice(-500); // keep at most 500 recent IDs
    localStorage.setItem(NOTIFICATIONS_READ_KEY, JSON.stringify(arr));
    window.dispatchEvent(
      new CustomEvent(NOTIFICATIONS_READ_EVENT, {
        detail: { readIds: arr, unreadCount: currentUnreadCount },
      })
    );
  } catch (err) {
    console.warn('[Notifications] Failed to save read notification:', err);
  }
}

export function markAllNotificationsAsRead(allIds: string[]): void {
  if (typeof window === 'undefined') return;
  try {
    const ids = getReadNotificationIds();
    for (const id of allIds) {
      ids.add(id);
    }
    const arr = Array.from(ids).slice(-500);
    localStorage.setItem(NOTIFICATIONS_READ_KEY, JSON.stringify(arr));
    window.dispatchEvent(
      new CustomEvent(NOTIFICATIONS_READ_EVENT, {
        detail: { readIds: arr, unreadCount: 0 },
      })
    );
  } catch (err) {
    console.warn('[Notifications] Failed to save all read notifications:', err);
  }
}
