export type DrillScenarioId =
  | 'room_failure'
  | 'gpu_lab_failure'
  | 'faculty_absence'
  | 'capacity_surge'
  | 'priority_reroute'
  | 'constraint_adjustment';

export type DrillSubTab = 'venues' | 'faculty' | 'policy' | 'results';

export interface RoomEntity {
  code: string;
  name?: string;
  room_code?: string;
  room_type?: string;
  capacity?: number;
  building?: string; // 'New Block' | 'Applied Facilities'
  floor?: number | string;
  is_gpu?: boolean;
  has_projector?: boolean;
}

export interface FacultyEntity {
  id?: string | number;
  name: string;
  cadre?: string; // 'Professor' | 'Associate Professor' | 'Assistant Professor' | 'Contract'
  department?: string;
  weekly_hours?: number;
  max_hours?: number;
  headroom?: number;
}

export interface SectionEntity {
  id?: string | number;
  name: string;
  year?: number | string;
  student_count?: number;
  quota_hours?: number;
}

export interface TimetableSlot {
  id?: string | number;
  section: string;
  day: string;
  period: number | string;
  subject: string;
  room: string;
  faculty?: string[] | string;
  facultyName?: string;
  facultyNames?: string[];
  type?: string;
  entry_type?: string;
}

export interface AgentVoteRecord {
  agent: string;
  label: string;
  vote: 'APPROVE' | 'REJECT';
  violations: number;
  has_veto_power?: boolean;
  rationale: string;
  ruleCode?: string;
  weight?: number;
}

export interface DrillRepairMetrics {
  moved_count: number;
  displaced_sections: string[];
  displaced_faculty?: string[];
  stability_score: number;
  risk_level?: string;
  weighted_change_cost?: number;
  quality_score?: number;
  execution_time_ms?: number;
}

export type DisruptionScope = 'IMMEDIATE' | 'TODAY' | 'REST_OF_WEEK' | 'FULL_WEEK';
export type RelocationPolicy = 'BLOCK_LOCALITY' | 'CAPACITY_MATCH' | 'MINIMAL_MOVES';
export type SubstitutionStrategy = 'AUTO_SUBSTITUTE' | 'AMALGAMATE' | 'RESCHEDULE';
