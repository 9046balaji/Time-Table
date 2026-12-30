import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ConfigPackageAndDraftCard } from '../ConfigPackageAndDraftCard';

const api = vi.hoisted(() => ({
  saveOnboardingDraft: vi.fn(), getOnboardingDraft: vi.fn(), dryRunConfigPackage: vi.fn(),
}));
vi.mock('@/lib/institutionsApi', () => ({ institutionsApi: api }));

const draft = {
  bootstrapJson: '{}', packageJson: '{"a":1}', adminEmail: '', year: 12, shift: 'PM',
  metadata: { country: 'CA', timezone: 'America/Toronto', month: 9 },
};

it('verifies all saved fields and rejects a changed shift on read-back', async () => {
  const onSave = vi.fn();
  const onResume = vi.fn();
  const props = { institutionId: 7, currentStep: 'calendar', draft, dirty: false, locked: false,
    onSave, onResume, onPackageChange: vi.fn(), onImported: vi.fn() };
  api.saveOnboardingDraft.mockResolvedValue({ data: { institution_id: 7, saved: true } });
  api.getOnboardingDraft.mockImplementation(() => ({
    data: { institution_id: 7, draft: api.saveOnboardingDraft.mock.calls.at(-1)?.[1] },
  }));
  render(<ConfigPackageAndDraftCard {...props} />);
  fireEvent.click(screen.getByText('Save Draft'));
  await screen.findByText(/Draft verified/);
  expect(onSave).toHaveBeenCalledWith(draft, expect.any(String));
  fireEvent.click(screen.getByText(/Resume Draft/i));
  await screen.findByText(/Draft restored/);
  expect(onResume).toHaveBeenCalledWith('calendar', draft, expect.any(String));
  api.getOnboardingDraft.mockImplementationOnce(() => ({
    data: { institution_id: 7, draft: {
      ...api.saveOnboardingDraft.mock.calls.at(-1)?.[1], fields: { ...draft, shift: 'AM' },
    } },
  }));
  fireEvent.click(screen.getByText('Save Draft'));
  await screen.findByRole('alert');
  expect(onSave).toHaveBeenCalledTimes(1);
});

it('surfaces 409 conflict with reload action when another admin updates the draft', async () => {
  const onSave = vi.fn();
  const onResume = vi.fn();
  api.saveOnboardingDraft.mockRejectedValueOnce({ response: { status: 409 } });
  render(<ConfigPackageAndDraftCard
    institutionId={7}
    currentStep="calendar"
    draft={draft}
    savedAt="2026-12-26T00:00:00.000Z"
    dirty
    locked={false}
    onSave={onSave}
    onResume={onResume}
    onPackageChange={vi.fn()}
    onImported={vi.fn()}
  />);
  fireEvent.click(screen.getByText('Save Draft'));
  expect(await screen.findByRole('alert')).toHaveTextContent(/Another administrator saved a newer draft/i);
  expect(screen.getByRole('button', { name: /Reload latest draft/i })).toBeInTheDocument();
  expect(api.saveOnboardingDraft).toHaveBeenCalledWith(
    7,
    expect.objectContaining({ expected_saved_at: '2026-12-26T00:00:00.000Z' }),
  );
  expect(onSave).not.toHaveBeenCalled();
});

it('offers download recovery when a saved draft format is incompatible', async () => {
  api.getOnboardingDraft.mockResolvedValueOnce({
    data: { institution_id: 7, draft: { format: 'legacy-unknown-v99', step: 'calendar' } },
  });
  render(<ConfigPackageAndDraftCard
    institutionId={7}
    currentStep="calendar"
    draft={draft}
    dirty={false}
    locked={false}
    onSave={vi.fn()}
    onResume={vi.fn()}
    onPackageChange={vi.fn()}
    onImported={vi.fn()}
  />);
  fireEvent.click(screen.getByText(/Resume Draft/i));
  expect(await screen.findByRole('alert')).toHaveTextContent(/cannot be restored automatically/i);
  expect(screen.getByRole('button', { name: /Download raw draft for recovery/i })).toBeInTheDocument();
});
