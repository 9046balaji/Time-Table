import type { ReactNode } from 'react';

export function PlatformWahaSessionGate({
  isPlatformAdmin,
  children,
}: {
  isPlatformAdmin: boolean;
  children: ReactNode;
}) {
  if (isPlatformAdmin) return <>{children}</>;

  return (
    <p
      role="status"
      className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100"
    >
      Shared WhatsApp pairing and restart controls are available to platform administrators only.
    </p>
  );
}
