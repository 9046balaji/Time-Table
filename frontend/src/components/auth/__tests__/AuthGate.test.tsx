import { useState } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthGate } from '../AuthGate';
import { clearAuthToken, setAuthToken } from '@/lib/auth';

function StatefulTenantPage() {
  const [count, setCount] = useState(0);
  return (
    <button type="button" onClick={() => setCount((value) => value + 1)}>
      count={count}
    </button>
  );
}

describe('AuthGate tenant session boundary', () => {
  beforeEach(() => {
    window.localStorage.clear();
    setAuthToken('tenant-a-session');
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200 }) as Response));
  });

  afterEach(() => {
    clearAuthToken();
    vi.unstubAllGlobals();
  });

  it('clears tenant selections and remounts page state after another tab switches sessions', async () => {
    window.localStorage.setItem('vfstr_selected_section', 'OLD-SECTION');
    render(<AuthGate><StatefulTenantPage /></AuthGate>);

    const button = await screen.findByRole('button', { name: 'count=0' });
    fireEvent.click(button);
    expect(screen.getByRole('button', { name: 'count=1' })).toBeInTheDocument();

    act(() => {
      window.localStorage.setItem('token', 'tenant-b-session');
      window.dispatchEvent(new StorageEvent('storage', {
        key: 'token',
        oldValue: 'tenant-a-session',
        newValue: 'tenant-b-session',
        storageArea: window.localStorage,
      }));
    });

    await waitFor(() => expect(screen.getByRole('button', { name: 'count=0' })).toBeInTheDocument());
    expect(window.localStorage.getItem('vfstr_selected_section')).toBeNull();
  });

  it('verifies a login token delivered to a signed-out tab by another tab', async () => {
    clearAuthToken();
    render(<AuthGate><StatefulTenantPage /></AuthGate>);
    expect(await screen.findByRole('heading', { name: 'Sign in to continue' })).toBeInTheDocument();

    act(() => {
      window.localStorage.setItem('token', 'new-institution-session');
      window.dispatchEvent(new StorageEvent('storage', {
        key: 'token',
        oldValue: null,
        newValue: 'new-institution-session',
        storageArea: window.localStorage,
      }));
    });

    expect(await screen.findByRole('button', { name: 'count=0' })).toBeInTheDocument();
  });

  it('does not prefill or render public demo credentials on the signed-out screen', async () => {
    clearAuthToken();
    render(<AuthGate><StatefulTenantPage /></AuthGate>);

    expect(await screen.findByRole('heading', { name: 'Sign in to continue' })).toBeInTheDocument();
    expect(screen.getByLabelText('Username or email')).toHaveValue('');
    expect(screen.getByLabelText('Password')).toHaveValue('');
    expect(screen.queryByText('Quick Sign-in')).not.toBeInTheDocument();
    expect(screen.queryByText(/College [AB]:/)).not.toBeInTheDocument();
  });
});
