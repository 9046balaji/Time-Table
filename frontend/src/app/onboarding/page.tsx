'use client';

import React, { useEffect, useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import { InstitutionOnboardingWizard } from '@/components/onboarding/InstitutionOnboardingWizard';
import { getApiBaseUrl } from '@/lib/api';
import { fetchCurrentUser } from '@/lib/auth';

export default function OnboardingPage() {
  const [allowed, setAllowed] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchCurrentUser(getApiBaseUrl())
      .then((result) => {
        if (cancelled) return;
        const role = String(result.data?.role || '').toUpperCase();
        setAllowed(result.ok && ['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN'].includes(role));
      })
      .catch(() => {
        if (!cancelled) setAllowed(false);
      });
    return () => { cancelled = true; };
  }, []);

  if (allowed === null) {
    return (
      <div className="p-8 text-sm text-slate-600 dark:text-slate-300">
        Checking permissions…
      </div>
    );
  }

  if (!allowed) {
    return (
      <div className="mx-auto max-w-2xl p-6 sm:p-10">
        <div role="alert" className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <h1 className="font-bold">Administrator access required</h1>
            <p className="mt-1">
              College Onboarding, effective configuration, and saved onboarding drafts are restricted to Institution Administrators and Super Administrators.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return <InstitutionOnboardingWizard />;
}
