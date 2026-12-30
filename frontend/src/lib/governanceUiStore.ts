import { create } from 'zustand';

export type RoomViewMode = 'table' | 'cards';

interface SelfServiceUiState {
  roomView: RoomViewMode;
  roomSearch: string;
  roomTypeFilter: string;
  roomStatusFilter: string;
  roomBlockFilter: string;
  roomOwnerFilter: 'ALL' | 'ASSIGNED' | 'UNASSIGNED';
  queueSearch: string;
  queueStatusFilter: string;
  queueEntityFilter: string;
  historySearch: string;
  historyActionFilter: string;
  setRoomView: (mode: RoomViewMode) => void;
  setRoomSearch: (q: string) => void;
  setRoomTypeFilter: (v: string) => void;
  setRoomStatusFilter: (v: string) => void;
  setRoomBlockFilter: (v: string) => void;
  setRoomOwnerFilter: (v: 'ALL' | 'ASSIGNED' | 'UNASSIGNED') => void;
  setQueueSearch: (q: string) => void;
  setQueueStatusFilter: (v: string) => void;
  setQueueEntityFilter: (v: string) => void;
  setHistorySearch: (q: string) => void;
  setHistoryActionFilter: (v: string) => void;
  resetRoomFilters: () => void;
  resetQueueFilters: () => void;
  resetAll: () => void;
}

const DEFAULT_SS = {
  roomView: 'table' as RoomViewMode,
  roomSearch: '',
  roomTypeFilter: 'ALL',
  roomStatusFilter: 'ALL',
  roomBlockFilter: 'ALL',
  roomOwnerFilter: 'ALL' as const,
  queueSearch: '',
  queueStatusFilter: 'ALL',
  queueEntityFilter: 'ALL',
  historySearch: '',
  historyActionFilter: 'ALL',
};

export const useSelfServiceUiStore = create<SelfServiceUiState>((set) => ({
  ...DEFAULT_SS,
  setRoomView: (roomView) => set({ roomView }),
  setRoomSearch: (roomSearch) => set({ roomSearch }),
  setRoomTypeFilter: (roomTypeFilter) => set({ roomTypeFilter }),
  setRoomStatusFilter: (roomStatusFilter) => set({ roomStatusFilter }),
  setRoomBlockFilter: (roomBlockFilter) => set({ roomBlockFilter }),
  setRoomOwnerFilter: (roomOwnerFilter) => set({ roomOwnerFilter }),
  setQueueSearch: (queueSearch) => set({ queueSearch }),
  setQueueStatusFilter: (queueStatusFilter) => set({ queueStatusFilter }),
  setQueueEntityFilter: (queueEntityFilter) => set({ queueEntityFilter }),
  setHistorySearch: (historySearch) => set({ historySearch }),
  setHistoryActionFilter: (historyActionFilter) => set({ historyActionFilter }),
  resetRoomFilters: () =>
    set({
      roomSearch: '',
      roomTypeFilter: 'ALL',
      roomStatusFilter: 'ALL',
      roomBlockFilter: 'ALL',
      roomOwnerFilter: 'ALL',
    }),
  resetQueueFilters: () =>
    set({ queueSearch: '', queueStatusFilter: 'ALL', queueEntityFilter: 'ALL' }),
  resetAll: () => set({ ...DEFAULT_SS }),
}));

export type PolicyProvenanceFilter = 'ALL' | 'SEED_PLACEHOLDER' | 'RECORDED_CHAIN';

interface AcademicPolicyUiState {
  provenanceFilter: PolicyProvenanceFilter;
  topicMatrixOpen: boolean;
  readinessOpen: boolean;
  proposalExpanded: boolean;
  setProvenanceFilter: (v: PolicyProvenanceFilter) => void;
  setTopicMatrixOpen: (v: boolean) => void;
  setReadinessOpen: (v: boolean) => void;
  setProposalExpanded: (v: boolean) => void;
}

export const useAcademicPolicyUiStore = create<AcademicPolicyUiState>((set) => ({
  provenanceFilter: 'ALL',
  topicMatrixOpen: true,
  readinessOpen: true,
  proposalExpanded: true,
  setProvenanceFilter: (provenanceFilter) => set({ provenanceFilter }),
  setTopicMatrixOpen: (topicMatrixOpen) => set({ topicMatrixOpen }),
  setReadinessOpen: (readinessOpen) => set({ readinessOpen }),
  setProposalExpanded: (proposalExpanded) => set({ proposalExpanded }),
}));
