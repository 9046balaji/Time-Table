import { create } from 'zustand';

export type OnboardingRuleFilter = 'all' | 'integrity' | 'HARD' | 'SOFT' | 'disabled';

interface OnboardingUiState {
  expandAllDays: boolean;
  ruleFilter: OnboardingRuleFilter;
  ruleSearch: string;
  setExpandAllDays: (next: boolean) => void;
  toggleExpandAllDays: () => void;
  setRuleFilter: (filter: OnboardingRuleFilter) => void;
  setRuleSearch: (query: string) => void;
  resetViewFilters: () => void;
}

export const useOnboardingUiStore = create<OnboardingUiState>((set) => ({
  expandAllDays: false,
  ruleFilter: 'all',
  ruleSearch: '',
  setExpandAllDays: (expandAllDays) => set({ expandAllDays }),
  toggleExpandAllDays: () => set((state) => ({ expandAllDays: !state.expandAllDays })),
  setRuleFilter: (ruleFilter) => set({ ruleFilter }),
  setRuleSearch: (ruleSearch) => set({ ruleSearch }),
  resetViewFilters: () => set({ ruleFilter: 'all', ruleSearch: '' }),
}));
