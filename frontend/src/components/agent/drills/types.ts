export type DrillScenarioId =
  | 'room_failure'
  | 'gpu_lab_failure'
  | 'faculty_absence'
  | 'capacity_surge'
  | 'priority_reroute'
  | 'constraint_adjustment';

export type DrillSubTab = 'venues' | 'faculty' | 'policy' | 'results';

export interface DrillEntities {
  classroom: string;
  gpuLab: string;
  facultyName: string;
  yr2Sec: string;
  yr3Secs: string[];
  yr4Sec: string;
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
  vote: 'APPROVE' | 'REJECT';
  violations: number;
  has_veto_power?: boolean;
  rationale: string;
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
