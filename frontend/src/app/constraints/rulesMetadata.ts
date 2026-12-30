/**
 * VFSTR ACSE Automated Timetable Scheduler
 * Rules & Constraints Engine Metadata & Presentation Dictionary
 *
 * Provides human-friendly names, plain-English pedagogical explanations,
 * real-world campus impacts, and clean parameter formatters for all 64
 * institutional rules (HC-01..15, SC-01..12, GRID-01..12, CADRE-01..10,
 * QUOTA-01..05, VENUE-01..05, TYPO-01..05).
 */

export interface RuleMetadata {
  code: string;
  friendlyName: string;
  shortSummary: string;
  plainDescription: string;
  whyItMatters: string;
  domainId: 'INVARIANTS' | 'PREFERENCES' | 'FACULTY' | 'TIME_GRID' | 'STUDENT_QUOTAS' | 'VENUES' | 'CUSTOM';
  categoryLabel: string;
  tags?: string[];
  formatParams?: (params: Record<string, any>) => Array<{ label: string; value: string }>;
}

export interface DomainTheme {
  accent: string;
  iconBg: string;
  iconBorder: string;
  iconText: string;
  badgeBg: string;
  badgeBorder: string;
  badgeText: string;
  headerBg: string;
  headerBorder: string;
  cardBorderHover: string;
  cardGlow: string;
  dotBg: string;
  sliderAccent: string;
}

export const DOMAIN_THEMES: Record<string, DomainTheme> = {
  INVARIANTS: {
    accent: 'rose',
    iconBg: 'bg-rose-50 dark:bg-rose-950/50',
    iconBorder: 'border-rose-200/80 dark:border-rose-900/60',
    iconText: 'text-rose-600 dark:text-rose-400',
    badgeBg: 'bg-rose-50/80 dark:bg-rose-950/40',
    badgeBorder: 'border-rose-200/70 dark:border-rose-900/50',
    badgeText: 'text-rose-700 dark:text-rose-300',
    headerBg: 'bg-gradient-to-r from-rose-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-rose-100 dark:border-rose-900/30',
    cardBorderHover: 'hover:border-rose-300 dark:hover:border-rose-800',
    cardGlow: 'from-rose-500/10 to-transparent',
    dotBg: 'bg-rose-500',
    sliderAccent: 'accent-rose-600',
  },
  PREFERENCES: {
    accent: 'indigo',
    iconBg: 'bg-indigo-50 dark:bg-indigo-950/50',
    iconBorder: 'border-indigo-200/80 dark:border-indigo-900/60',
    iconText: 'text-indigo-600 dark:text-indigo-400',
    badgeBg: 'bg-indigo-50/80 dark:bg-indigo-950/40',
    badgeBorder: 'border-indigo-200/70 dark:border-indigo-900/50',
    badgeText: 'text-indigo-700 dark:text-indigo-300',
    headerBg: 'bg-gradient-to-r from-indigo-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-indigo-100 dark:border-indigo-900/30',
    cardBorderHover: 'hover:border-indigo-300 dark:hover:border-indigo-800',
    cardGlow: 'from-indigo-500/10 to-transparent',
    dotBg: 'bg-indigo-500',
    sliderAccent: 'accent-indigo-600',
  },
  FACULTY: {
    accent: 'blue',
    iconBg: 'bg-blue-50 dark:bg-blue-950/50',
    iconBorder: 'border-blue-200/80 dark:border-blue-900/60',
    iconText: 'text-blue-600 dark:text-blue-400',
    badgeBg: 'bg-blue-50/80 dark:bg-blue-950/40',
    badgeBorder: 'border-blue-200/70 dark:border-blue-900/50',
    badgeText: 'text-blue-700 dark:text-blue-300',
    headerBg: 'bg-gradient-to-r from-blue-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-blue-100 dark:border-blue-900/30',
    cardBorderHover: 'hover:border-blue-300 dark:hover:border-blue-800',
    cardGlow: 'from-blue-500/10 to-transparent',
    dotBg: 'bg-blue-500',
    sliderAccent: 'accent-blue-600',
  },
  TIME_GRID: {
    accent: 'amber',
    iconBg: 'bg-amber-50 dark:bg-amber-950/50',
    iconBorder: 'border-amber-200/80 dark:border-amber-900/60',
    iconText: 'text-amber-600 dark:text-amber-400',
    badgeBg: 'bg-amber-50/80 dark:bg-amber-950/40',
    badgeBorder: 'border-amber-200/70 dark:border-amber-900/50',
    badgeText: 'text-amber-800 dark:text-amber-300',
    headerBg: 'bg-gradient-to-r from-amber-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-amber-100 dark:border-amber-900/30',
    cardBorderHover: 'hover:border-amber-300 dark:hover:border-amber-800',
    cardGlow: 'from-amber-500/10 to-transparent',
    dotBg: 'bg-amber-500',
    sliderAccent: 'accent-amber-600',
  },
  STUDENT_QUOTAS: {
    accent: 'emerald',
    iconBg: 'bg-emerald-50 dark:bg-emerald-950/50',
    iconBorder: 'border-emerald-200/80 dark:border-emerald-900/60',
    iconText: 'text-emerald-600 dark:text-emerald-400',
    badgeBg: 'bg-emerald-50/80 dark:bg-emerald-950/40',
    badgeBorder: 'border-emerald-200/70 dark:border-emerald-900/50',
    badgeText: 'text-emerald-700 dark:text-emerald-300',
    headerBg: 'bg-gradient-to-r from-emerald-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-emerald-100 dark:border-emerald-900/30',
    cardBorderHover: 'hover:border-emerald-300 dark:hover:border-emerald-800',
    cardGlow: 'from-emerald-500/10 to-transparent',
    dotBg: 'bg-emerald-500',
    sliderAccent: 'accent-emerald-600',
  },
  VENUES: {
    accent: 'teal',
    iconBg: 'bg-teal-50 dark:bg-teal-950/50',
    iconBorder: 'border-teal-200/80 dark:border-teal-900/60',
    iconText: 'text-teal-600 dark:text-teal-400',
    badgeBg: 'bg-teal-50/80 dark:bg-teal-950/40',
    badgeBorder: 'border-teal-200/70 dark:border-teal-900/50',
    badgeText: 'text-teal-700 dark:text-teal-300',
    headerBg: 'bg-gradient-to-r from-teal-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-teal-100 dark:border-teal-900/30',
    cardBorderHover: 'hover:border-teal-300 dark:hover:border-teal-800',
    cardGlow: 'from-teal-500/10 to-transparent',
    dotBg: 'bg-teal-500',
    sliderAccent: 'accent-teal-600',
  },
  CUSTOM: {
    accent: 'purple',
    iconBg: 'bg-purple-50 dark:bg-purple-950/50',
    iconBorder: 'border-purple-200/80 dark:border-purple-900/60',
    iconText: 'text-purple-600 dark:text-purple-400',
    badgeBg: 'bg-purple-50/80 dark:bg-purple-950/40',
    badgeBorder: 'border-purple-200/70 dark:border-purple-900/50',
    badgeText: 'text-purple-700 dark:text-purple-300',
    headerBg: 'bg-gradient-to-r from-purple-500/[0.04] via-transparent to-transparent',
    headerBorder: 'border-purple-100 dark:border-purple-900/30',
    cardBorderHover: 'hover:border-purple-300 dark:hover:border-purple-800',
    cardGlow: 'from-purple-500/10 to-transparent',
    dotBg: 'bg-purple-500',
    sliderAccent: 'accent-purple-600',
  },
};

export function getDomainTheme(domainId: string): DomainTheme {
  return DOMAIN_THEMES[domainId] || DOMAIN_THEMES.INVARIANTS;
}

export interface DomainSection {
  id: 'INVARIANTS' | 'PREFERENCES' | 'FACULTY' | 'TIME_GRID' | 'STUDENT_QUOTAS' | 'VENUES' | 'CUSTOM';
  label: string;
  shortLabel: string;
  iconName: string;
  badgeColor: 'rose' | 'indigo' | 'blue' | 'amber' | 'emerald' | 'cyan' | 'purple';
  description: string;
  match: (code: string, isCustom?: boolean) => boolean;
}

export const DOMAIN_SECTIONS: DomainSection[] = [
  {
    id: 'INVARIANTS',
    label: 'Zero-Clash Invariants (Hard)',
    shortLabel: 'Invariants',
    iconName: 'ShieldAlert',
    badgeColor: 'rose',
    description: 'Non-negotiable physical constraints. Must have 0 violations; solver never relaxes these.',
    match: (code, isCustom) => !isCustom && code.startsWith('HC-'),
  },
  {
    id: 'PREFERENCES',
    label: 'Optimization Preferences (Soft)',
    shortLabel: 'Preferences',
    iconName: 'Sliders',
    badgeColor: 'indigo',
    description: 'Multi-objective quality goals weighted by penalty points (0–100) to balance fatigue and spacing.',
    match: (code, isCustom) => !isCustom && code.startsWith('SC-'),
  },
  {
    id: 'FACULTY',
    label: 'Faculty Teaching Limits & Cadre Caps',
    shortLabel: 'Faculty Caps',
    iconName: 'GraduationCap',
    badgeColor: 'blue',
    description: 'Statutory weekly teaching hour limits and administrative relief caps for Deans, HoDs, and Professors.',
    match: (code, isCustom) => !isCustom && code.startsWith('CADRE-'),
  },
  {
    id: 'TIME_GRID',
    label: 'Daily Schedule & Campus Recesses',
    shortLabel: 'Daily Grid',
    iconName: 'Clock',
    badgeColor: 'amber',
    description: 'Campus operating schedule: 8 discrete 50-minute periods, morning tea recess, and 60-minute lunch.',
    match: (code, isCustom) => !isCustom && code.startsWith('GRID-'),
  },
  {
    id: 'STUDENT_QUOTAS',
    label: 'Student Quotas & Course Structures',
    shortLabel: 'Quotas & Courses',
    iconName: 'BookOpen',
    badgeColor: 'emerald',
    description: 'Weekly student teaching quotas by year (Yr 2: 36h, Yr 3: 45h, Yr 4: 39h), library, and course typologies.',
    match: (code, isCustom) => !isCustom && (code.startsWith('QUOTA-') || code.startsWith('TYPO-')),
  },
  {
    id: 'VENUES',
    label: 'Room & Laboratory Policies',
    shortLabel: 'Venues & Labs',
    iconName: 'Building2',
    badgeColor: 'cyan',
    description: 'Configured theory classrooms, computer labs, specialized labs, and capstone project rooms per institution.',
    match: (code, isCustom) => !isCustom && code.startsWith('VENUE-'),
  },
  {
    id: 'CUSTOM',
    label: 'Custom Institutional Rules',
    shortLabel: 'Custom',
    iconName: 'Sparkles',
    badgeColor: 'purple',
    description: 'User-defined custom rules and department-specific overrides created by timetable coordinators.',
    match: (_, isCustom) => Boolean(isCustom),
  },
];

export const RULE_METADATA_MAP: Record<string, RuleMetadata> = {
  // ==========================================
  // HARD CONSTRAINTS (HC-01 to HC-15)
  // ==========================================
  'HC-01': {
    code: 'HC-01',
    friendlyName: 'Prevent Room Double-Booking',
    shortSummary: 'No classroom or lab can host two different classes simultaneously.',
    plainDescription: 'Guarantees that each physical room is assigned to at most one class per time period, preventing room collisions.',
    whyItMatters: 'Eliminates physical clashes where two batches arrive at the same classroom simultaneously.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Venues & Rooms',
    tags: ['Zero Clash', 'Physical Room Gate'],
    formatParams: (p) => [
      { label: 'Combined Cohorts', value: p.allow_combined_cohorts ? 'Allowed for joint cohorts' : 'Strict' },
    ],
  },
  'HC-02': {
    code: 'HC-02',
    friendlyName: 'Prevent Faculty Double-Booking',
    shortSummary: 'No instructor can be scheduled to teach two classes at the same time.',
    plainDescription: 'Ensures no faculty member is booked in multiple locations or sections during the same discrete period.',
    whyItMatters: 'Guarantees an instructor is never in two places at once.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Faculty Workload',
    tags: ['Zero Clash', 'Instructor Exclusivity'],
    formatParams: (p) => [
      { label: 'Key Matching', value: p.normalize_name_keys ? 'Normalized Name Keys' : 'Exact' },
    ],
  },
  'HC-03': {
    code: 'HC-03',
    friendlyName: 'Prevent Student Batch Overlap',
    shortSummary: 'A student section cannot have multiple classes in the same period.',
    plainDescription: 'Guarantees that students in any section have exactly one scheduled course during any teaching period.',
    whyItMatters: 'Ensures students never have overlapping lectures or conflicting lab sessions.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Student Quotas',
    tags: ['Zero Clash', 'Section Exclusivity'],
  },
  'HC-04': {
    code: 'HC-04',
    friendlyName: 'Enforce Required Syllabus Contact Hours',
    shortSummary: 'Every course must fulfill its exact required weekly teaching hours.',
    plainDescription: 'Ensures the solver allocates exactly the prescribed weekly periods for each theory, lab, and tutorial course.',
    whyItMatters: 'Prevents syllabus deficits and guarantees statutory AICTE/UGC credit requirements are met.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Student Quotas',
    tags: ['Curriculum', 'Syllabus Hours'],
  },
  'HC-05': {
    code: 'HC-05',
    friendlyName: 'Room Seating Capacity Fit',
    shortSummary: 'Assigned rooms must have enough seats for the enrolled students.',
    plainDescription: 'Verifies that physical room capacity is greater than or equal to section enrollment count.',
    whyItMatters: 'Prevents placing large batches in small rooms where students would lack desks.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Venues & Rooms',
    tags: ['Capacity', 'Seating Audit'],
    formatParams: (p) => [
      { label: 'Seat Safety Margin', value: `${p.margin_seats ?? 0} seats` },
    ],
  },
  'HC-06': {
    code: 'HC-06',
    friendlyName: 'Correct Venue Type (Labs vs. Classrooms)',
    shortSummary: 'Practical sessions go to Computer/GPU Labs; Theory to Classrooms.',
    plainDescription: 'Restricts laboratory sessions to specialized computer/GPU labs, and theoretical lectures to classrooms.',
    whyItMatters: 'Stops programming labs from being mistakenly scheduled in rooms without desktop computers.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Venues & Rooms',
    tags: ['Lab Routing', 'Facility Type'],
    formatParams: (p) => [
      { label: 'Valid Lab Types', value: Array.isArray(p.allowed_lab_types) ? p.allowed_lab_types.join(', ') : 'computer_lab, gpu_lab' },
    ],
  },
  'HC-07': {
    code: 'HC-07',
    friendlyName: 'Protect Morning Tea & Lunch Breaks',
    shortSummary: 'No classes permitted during configured break or lunch windows.',
    plainDescription: 'Completely blocks periods corresponding to non-teaching recess and lunch intervals defined in the institution calendar.',
    whyItMatters: 'Protects student and staff well-being, guaranteeing dedicated meal and refreshment times.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Recess Lock', 'Campus Timings'],
    formatParams: (p) => [
      { label: 'Morning Tea', value: p.morning_break || 'Per institution calendar' },
      { label: 'Lunch Break', value: p.lunch_break || 'Per institution calendar' },
    ],
  },
  'HC-08': {
    code: 'HC-08',
    friendlyName: 'Continuous Labs & Lunchtime Guard',
    shortSummary: '2h and 3h practical labs must not be split across lunch.',
    plainDescription: 'Enforces that 2-hour and 3-hour labs occur continuously in the same room. 3-hour labs may only start at Period 3 or Period 6.',
    whyItMatters: 'Prevents cutting experiments in half across the 60-minute institutional lunch break.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Lab Continuity', 'Lunch Guard'],
    formatParams: (p) => [
      { label: '3-Hour Lab Starts', value: p.valid_3h_starts ? `Periods ${p.valid_3h_starts.join(' & ')}` : 'P3 & P6 only' },
      { label: '2-Hour Lab Starts', value: p.valid_2h_starts ? `Periods ${p.valid_2h_starts.join(', ')}` : 'P1, P3, P4, P6, P7' },
    ],
  },
  'HC-09': {
    code: 'HC-09',
    friendlyName: 'Reserved Slots for Minors & Honors',
    shortSummary: 'Universal elective periods locked to Wed P7-P8 and Thu P7-P8.',
    plainDescription: 'Protects university-wide Minor and Honor elective slots so students from different branches can attend shared electives.',
    whyItMatters: 'Guarantees minor degree courses never clash with departmental core theory classes.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Minors / Honors', 'Cross-Branch'],
    formatParams: (p) => [
      { label: 'Primary Slot', value: p.primary_slot ? `${p.primary_slot.day} P${p.primary_slot.periods?.join('-')}` : 'WED P7-P8' },
      { label: 'Secondary Slot', value: p.secondary_slot ? `${p.secondary_slot.day} P${p.secondary_slot.periods?.join('-')}` : 'THU P7-P8' },
    ],
  },
  'HC-10': {
    code: 'HC-10',
    friendlyName: '4th-Year Self-Learning Morning Slots (SL/EL)',
    shortSummary: 'Periods 1–2 reserved for 4th-year experiential learning & projects.',
    plainDescription: 'Reserves exactly twelve single-period SL/EL starts: Periods 1 and 2 on each teaching day from Monday through Saturday.',
    whyItMatters: 'Gives graduating students uninterrupted mornings for placement preparation, internships, and capstone work.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Final Year', 'Experiential Learning'],
    formatParams: () => [
      { label: 'Year-4 SL/EL', value: 'P1-P2, Monday-Saturday (12 single periods)' },
    ],
  },
  'HC-11': {
    code: 'HC-11',
    friendlyName: 'No Early Morning Teaching for Senior Leaders',
    shortSummary: 'Protects configured early periods for administrative leadership duties.',
    plainDescription: 'Guarantees 0% teaching allocation in the institution-configured excluded periods for designated leaders.',
    whyItMatters: 'Protects leadership windows for executive meetings, governance, and campus oversight.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Faculty Workload',
    tags: ['Leadership', 'Admin Protected'],
    formatParams: (p) => [
      { label: 'Excluded Periods', value: p.excluded_periods ? `Periods ${p.excluded_periods.join(', ')}` : 'Configured per institution' },
      { label: 'Covered Roles', value: p.roles ? p.roles.join(', ') : 'Configured leadership roles' },
    ],
  },
  'HC-12': {
    code: 'HC-12',
    friendlyName: 'Weekly Student Teaching Caps by Year',
    shortSummary: 'Strict weekly hours: Yr 2: 36h, Yr 3: 45h, Yr 4: 39h.',
    plainDescription: 'Enforces statutory weekly teaching contact hour ceilings for each student cohort year.',
    whyItMatters: 'Prevents student overloading and ensures adherence to approved curriculum credit frameworks.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Student Quotas',
    tags: ['Curriculum Caps', 'Yearly Quotas'],
    formatParams: (p) => [
      { label: 'Year 2 Quota', value: `${p.year_2_quota ?? 36} hrs/wk (max 6/day)` },
      { label: 'Year 3 Quota', value: `${p.year_3_quota ?? 45} hrs/wk (max 8/day)` },
      { label: 'Year 4 Quota', value: `${p.year_4_quota ?? 39} hrs/wk (max 7/day)` },
    ],
  },
  'HC-13': {
    code: 'HC-13',
    friendlyName: 'Synchronize Combined Cohort Classes',
    shortSummary: 'Simultaneously schedule 26 official cross-branch merged classes.',
    plainDescription: 'Ensures that declared joint courses (e.g. II CSBS + II DS-A) share identical timetable periods, instructor, and classroom.',
    whyItMatters: 'Prevents combined sections from being scheduled at mismatched times, preventing teacher collisions.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Student Quotas',
    tags: ['Combined Cohorts', 'Joint Lectures'],
    formatParams: (p) => [
      { label: 'Official Merged Directives', value: `${p.total_directives ?? 26} shared cohort pairs` },
    ],
  },
  'HC-14': {
    code: 'HC-14',
    friendlyName: 'Mid-Week Library Hour for 2nd Year',
    shortSummary: '2nd-year sections receive exactly 1 library period on Wednesday.',
    plainDescription: 'Allocates exactly 1 scheduled library slot per week for 2nd-year sections on Wednesday mid-day (Periods 3, 4, or 5).',
    whyItMatters: 'Fosters independent research habits in sophomore year before intensive junior-year coursework.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Student Quotas',
    tags: ['Library Study', 'Sophomore Year'],
    formatParams: (p) => [
      { label: 'Weekly Slots', value: `${p.year_2_slots ?? 1} slot (Year 2 only)` },
      { label: 'Placement Window', value: 'Wednesday P3, P4, or P5' },
    ],
  },
  'HC-15': {
    code: 'HC-15',
    friendlyName: 'Lock Wednesday Period 5 for Student Counselling',
    shortSummary: 'Approved slot locked for student mentoring/counselling.',
    plainDescription: 'Universally reserves Wednesday Period 5 across all sections and faculty for student counselling and mentoring.',
    whyItMatters: 'Provides dedicated, university-wide time for proctor meetings, academic guidance, and student support.',
    domainId: 'INVARIANTS',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Mentoring Lock', 'Student Welfare'],
    formatParams: (p) => [
      { label: 'Locked Window', value: p.day && p.period ? `${p.day} Period ${p.period}` : 'Per approved COUNSELLING policy' },
    ],
  },

  // ==========================================
  // SOFT CONSTRAINTS (SC-01 to SC-12)
  // ==========================================
  'SC-01': {
    code: 'SC-01',
    friendlyName: 'Balanced Faculty Weekly Workload',
    shortSummary: 'Distribute teaching hours fairly according to academic rank.',
    plainDescription: 'Penalizes exceeding target weekly contact hours (Prof: 12h, Assoc: 14h, Asst: 16h, Contract: 18-26h).',
    whyItMatters: 'Maintains fairness and prevents junior teachers from bearing an unequal instructional load.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Faculty Workload',
    tags: ['Workload Equity', 'AICTE Norms'],
    formatParams: (p) => [
      { label: 'Prof Max', value: `${p.prof_max ?? 12}h` },
      { label: 'Assoc Prof Max', value: `${p.assoc_max ?? 14}h` },
      { label: 'Asst Prof Max', value: `${p.asst_max ?? 16}h` },
      { label: 'Contract Max', value: `${p.contract_max ?? 18}h` },
    ],
  },
  'SC-02': {
    code: 'SC-02',
    friendlyName: 'Limit Daily Classes per Teacher (Fatigue Reduction)',
    shortSummary: 'Cap teachers at 4–5 classes/day; max 4 continuous periods.',
    plainDescription: 'Penalizes assigning faculty to more than 4–5 teaching periods in a single day, or >4 periods without a break.',
    whyItMatters: 'Protects teachers from vocal and mental exhaustion, ensuring high teaching effectiveness.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Faculty Workload',
    tags: ['Fatigue Mitigation', 'Daily Cap'],
    formatParams: (p) => [
      { label: 'Daily Limit', value: `Max ${p.max_daily_classes ?? 5} classes/day` },
      { label: 'Continuous Limit', value: `Max ${p.max_consecutive_periods ?? 4} periods` },
    ],
  },
  'SC-03': {
    code: 'SC-03',
    friendlyName: 'Faculty Subject Preference (advisory)',
    shortSummary: 'Saved preference data is not applied by the current solver.',
    plainDescription: 'This rule is not evaluated. Approved ranking and competency-match semantics are unavailable, so saved preferences and competency ratings do not change assignments or solver scores.',
    whyItMatters: 'An institution must define approved ranking, qualification, and missing-rating behavior before this rule can affect scheduling.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Faculty Workload',
    tags: ['Faculty Preference', 'Competency Match'],
  },
  'SC-04': {
    code: 'SC-04',
    friendlyName: 'Spread Lectures Evenly Across Weekdays',
    shortSummary: 'Spread recurring course lectures across alternating days (Mon-Wed-Fri).',
    plainDescription: 'Penalizes bunching multiple theory lectures of the same subject on consecutive days, encouraging spaced repetition.',
    whyItMatters: 'Students retain concepts significantly better when lectures are spaced throughout the week.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Spaced Repetition', 'Day Spreading'],
    formatParams: (p) => [
      { label: 'Entropy Target', value: `≥ ${p.min_entropy ?? 0.75}` },
    ],
  },
  'SC-05': {
    code: 'SC-05',
    friendlyName: 'Right-Size Classroom Allocations',
    shortSummary: 'Avoid assigning small batches (<40) to huge lecture halls (>100 seats).',
    plainDescription: 'Penalizes assigning small classes to oversized auditoriums, reserving large spaces for full cohorts.',
    whyItMatters: 'Prevents wasteful venue usage and keeps large halls open for combined cohorts.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Venues & Rooms',
    tags: ['Space Efficiency', 'Room Fit'],
  },
  'SC-06': {
    code: 'SC-06',
    friendlyName: 'High-Performance GPU Lab Placement',
    shortSummary: 'Route GPU-required courses to configured GPU-capable labs.',
    plainDescription: 'Directs GPU-dependent curriculum (DL, CV, MLOps, Generative AI) specifically to hardware-accelerated labs.',
    whyItMatters: 'Ensures AI students have access to dedicated NVIDIA GPU workstations for training models.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Venues & Rooms',
    tags: ['AI / GPU Labs', 'CUDA Hardware'],
    formatParams: (p) => [
      { label: 'GPU-Capable Labs', value: Array.isArray(p.gpu_labs) && p.gpu_labs.length ? p.gpu_labs.join(', ') : 'Per institution room config' },
    ],
  },
  'SC-07': {
    code: 'SC-07',
    friendlyName: 'Minimize Campus Walking Sprints',
    shortSummary: 'Reduce rushing between New Block and Applied Facilities.',
    plainDescription: 'Minimizes student and faculty transitions between distant campus buildings within the same day.',
    whyItMatters: 'Saves students and professors from rushing across distant campus buildings between consecutive periods.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Campus Transit', 'Transit Penalty'],
    formatParams: (p) => [
      { label: 'Zero-Transit Goal', value: `${p.zero_transit_target_pct ?? 70}% of class days in 1 block` },
    ],
  },
  'SC-08': {
    code: 'SC-08',
    friendlyName: 'Stagger Lab Start Times',
    shortSummary: 'Rotate lab start periods across sections to avoid corridor congestion.',
    plainDescription: 'Distributes practical lab start times across Periods 1, 3, and 6 so not all 44 sections enter labs at the same time.',
    whyItMatters: 'Prevents corridor bottlenecks and reduces simultaneous load on university computer servers.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Corridor Flow', 'Staggered Starts'],
  },
  'SC-09': {
    code: 'SC-09',
    friendlyName: 'Morning Core Theory & Afternoon Practical Labs',
    shortSummary: 'Schedule demanding lectures in P3–P5; active sessions in P6–P8.',
    plainDescription: 'Prefers morning hours (Periods 3–5) for complex math/theory, and afternoon hours (Periods 6–8) for active coding.',
    whyItMatters: 'Aligns with student cognitive energy: high concentration before lunch, hands-on activity post-lunch.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Cognitive Rhythm', 'Pedagogical Timing'],
    formatParams: (p) => [
      { label: 'Morning Theory Goal', value: `${p.morning_theory_target_pct ?? 75}% in P3–P5` },
      { label: 'Afternoon Lab Goal', value: `${p.afternoon_active_target_pct ?? 73}% in P6–P8` },
    ],
  },
  'SC-10': {
    code: 'SC-10',
    friendlyName: 'Place Tutorials at Start or Mid-Day',
    shortSummary: 'Prefer scheduling 1-hour problem-solving tutorials at Period 1 or Period 6.',
    plainDescription: 'Favors bookend periods (Period 1 morning warmup or Period 6 post-lunch transition) for single-hour tutorials.',
    whyItMatters: 'Problem-solving tutorials provide an active morning engagement or an alert bridge after lunch.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Tutorial Slots', 'Active Warmup'],
    formatParams: (p) => [
      { label: 'Preferred Periods', value: p.preferred_periods ? `Periods ${p.preferred_periods.join(' & ')}` : 'Period 1 & 6' },
    ],
  },
  'SC-11': {
    code: 'SC-11',
    friendlyName: 'Eliminate Idle Gaps in Student Schedules',
    shortSummary: 'Prevent random 1-hour idle breaks in daily student schedules.',
    plainDescription: 'Penalizes fragmented schedules with isolated free hours, packing classes into smooth, continuous learning blocks.',
    whyItMatters: 'Prevents students from being stranded on campus waiting between disjointed classes.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Student Quotas',
    tags: ['Compact Schedule', 'No Idle Gaps'],
  },
  'SC-12': {
    code: 'SC-12',
    friendlyName: 'End-of-Day Quiet Hour (Period 8)',
    shortSummary: 'Prefer leaving Period 8 (03:15–04:05 PM) open when possible.',
    plainDescription: 'Applies a small soft preference to leave the last period open for student self-study, transit, and sports.',
    whyItMatters: 'Assists day-scholar commuters catching early university transit buses and supports student activities.',
    domainId: 'PREFERENCES',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Quiet Hour', 'Commuter Friendly'],
  },

  // ==========================================
  // CAMPUS TIMETABLE GRID (GRID-01 to GRID-12)
  // ==========================================
  'GRID-01': {
    code: 'GRID-01',
    friendlyName: '6 Operating Days per Week (Mon – Sat)',
    shortSummary: 'Instructional schedule runs Monday through Saturday.',
    plainDescription: 'Configures the 6-day academic calendar from Monday to Saturday, providing 48 discrete slots per week.',
    whyItMatters: 'Standard university academic calendar structure for technical universities.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Calendar Days', 'Mon–Sat'],
    formatParams: (p) => [
      { label: 'Days', value: p.days ? p.days.join(', ') : 'MON, TUE, WED, THU, FRI, SAT' },
    ],
  },
  'GRID-02': {
    code: 'GRID-02',
    friendlyName: '8 Discrete Periods per Day (48 Slots Weekly)',
    shortSummary: 'Each day is partitioned into 8 discrete 50-minute teaching slots.',
    plainDescription: 'Defines the daily 8-period mathematical grid used by CP-SAT solver and conflict validator.',
    whyItMatters: 'Provides the fundamental discrete time slots for conflict-free scheduling.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Daily Periods', '48 Slots Total'],
    formatParams: (p) => [
      { label: 'Periods / Day', value: `${p.periods_per_day ?? 8} periods` },
      { label: 'Weekly Total', value: `${p.weekly_total_slots ?? 48} slots` },
    ],
  },
  'GRID-03': {
    code: 'GRID-03',
    friendlyName: 'Period 1 (Configured Time Grid)',
    shortSummary: 'Opening instructional period from the institution calendar.',
    plainDescription: 'Defined by the institution’s approved bell schedule and applicable academic policy.',
    whyItMatters: 'Opening instructional period.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Time Grid', 'Configurable'],
    formatParams: (p) => [
      { label: 'Window', value: p.start && p.end ? `${p.start} – ${p.end}` : 'Configured per institution' },
      { label: 'Duration', value: p.duration_mins != null ? `${p.duration_mins} mins` : 'Configured per institution' },
    ],
  },
  'GRID-04': {
    code: 'GRID-04',
    friendlyName: 'Period 2 (Configured Time Grid)',
    shortSummary: 'Second instructional period from the institution calendar.',
    plainDescription: 'Defined by the institution’s approved bell schedule and applicable academic policy.',
    whyItMatters: 'Second instructional period.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Time Grid', 'Configurable'],
    formatParams: (p) => [
      { label: 'Window', value: p.start && p.end ? `${p.start} – ${p.end}` : 'Per institution calendar' },
      { label: 'Duration', value: p.duration_mins != null ? `${p.duration_mins} mins` : 'Per institution calendar' },
    ],
  },
  'GRID-05': {
    code: 'GRID-05',
    friendlyName: 'Configured Break Interval',
    shortSummary: 'Institution-configured non-teaching recess interval.',
    plainDescription: 'Non-teaching recess defined by the institution calendar. Standard teaching is strictly prohibited.',
    whyItMatters: 'Campus rest break for faculty and students.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Break Interval', 'Blocked'],
    formatParams: (p) => [
      { label: 'Break Window', value: p.start && p.end ? `${p.start} – ${p.end}` : 'Per institution calendar' },
      { label: 'Duration', value: p.duration_mins != null ? `${p.duration_mins} mins` : 'Per institution calendar' },
    ],
  },
  'GRID-06': {
    code: 'GRID-06',
    friendlyName: 'Period 3 (Configured Time Grid)',
    shortSummary: 'Third instructional period from the institution calendar.',
    plainDescription: 'Defined by the institution’s approved bell schedule and applicable academic policy.',
    whyItMatters: 'Third instructional period.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Time Grid', 'Configurable'],
    formatParams: (p) => [
      { label: 'Window', value: p.start && p.end ? `${p.start} – ${p.end}` : 'Per institution calendar' },
      { label: 'Duration', value: `${p.duration_mins ?? 50} mins` },
    ],
  },
  'GRID-07': {
    code: 'GRID-07',
    friendlyName: 'Period 4: Late Morning Slot (11:00 – 11:50 AM)',
    shortSummary: '11:00–11:50 AM. Core theory lecture slot.',
    plainDescription: 'Mid-morning theory lecture slot. 3-hour labs are forbidden from starting here to prevent crossing lunch.',
    whyItMatters: 'Core lecture period.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['11:00–11:50', '50 Mins'],
    formatParams: (p) => [
      { label: 'Window', value: `${p.start || '11:00'} – ${p.end || '11:50'}` },
      { label: 'Duration', value: `${p.duration_mins ?? 50} mins` },
    ],
  },
  'GRID-08': {
    code: 'GRID-08',
    friendlyName: 'Period 5: Pre-Lunch Slot (11:50 AM – 12:40 PM)',
    shortSummary: '11:50 AM – 12:40 PM. Wednesday locked for student counselling.',
    plainDescription: 'Late morning lecture period immediately before lunch. Wednesday P5 is locked for student mentoring.',
    whyItMatters: 'Pre-lunch teaching slot.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['11:50–12:40', 'Wed Mentoring'],
    formatParams: (p) => [
      { label: 'Window', value: `${p.start || '11:50'} – ${p.end || '12:40'}` },
      { label: 'Duration', value: `${p.duration_mins ?? 50} mins` },
    ],
  },
  'GRID-09': {
    code: 'GRID-09',
    friendlyName: 'Institutional Lunch Break (12:40 – 01:40 PM)',
    shortSummary: '60-minute mandatory campus lunch break.',
    plainDescription: 'University-wide 60-minute lunch recess. Zero academic classes may be scheduled.',
    whyItMatters: 'Campus dining and recreation window.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['Lunch Break', '60 Mins Blocked'],
    formatParams: (p) => [
      { label: 'Lunch Window', value: p.start && p.end ? `${p.start} – ${p.end}` : 'Per institution calendar' },
      { label: 'Duration', value: `${p.duration_mins ?? 60} mins` },
    ],
  },
  'GRID-10': {
    code: 'GRID-10',
    friendlyName: 'Period 6: Afternoon Lab & Tutorial Slot (01:40 – 02:30 PM)',
    shortSummary: '01:40–02:30 PM. Afternoon active session start; valid for 3h labs.',
    plainDescription: 'First afternoon period. Designated start point for 3-hour afternoon continuous laboratory sessions.',
    whyItMatters: 'Prime afternoon practical session start.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['01:40–02:30', 'Lab Start'],
    formatParams: (p) => [
      { label: 'Window', value: `${p.start || '13:40'} – ${p.end || '14:30'}` },
      { label: 'Duration', value: `${p.duration_mins ?? 50} mins` },
    ],
  },
  'GRID-11': {
    code: 'GRID-11',
    friendlyName: 'Period 7: Mid-Afternoon Slot (02:30 – 03:15 PM)',
    shortSummary: '02:30–03:15 PM. Minors & Honors primary locked on Wed/Thu.',
    plainDescription: 'Mid-afternoon period. Wed & Thu P7-P8 are reserved for university-wide Minor/Honor electives.',
    whyItMatters: 'Afternoon academic period.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['02:30–03:15', '45 Mins'],
    formatParams: (p) => [
      { label: 'Window', value: `${p.start || '14:30'} – ${p.end || '15:15'}` },
      { label: 'Duration', value: `${p.duration_mins ?? 45} mins` },
    ],
  },
  'GRID-12': {
    code: 'GRID-12',
    friendlyName: 'Period 8: Closing Afternoon Slot (03:15 – 04:05 PM)',
    shortSummary: '03:15–04:05 PM. Quiet hour preference for self-study and transit.',
    plainDescription: 'Final afternoon period. Soft constraint encourages leaving this open where possible for transit or study.',
    whyItMatters: 'Closing session of the academic day.',
    domainId: 'TIME_GRID',
    categoryLabel: 'Daily Grid & Breaks',
    tags: ['03:15–04:05', '50 Mins'],
    formatParams: (p) => [
      { label: 'Window', value: `${p.start || '15:15'} – ${p.end || '16:05'}` },
      { label: 'Duration', value: `${p.duration_mins ?? 50} mins` },
    ],
  },

  // ==========================================
  // FACULTY CADRES & LIMITS (CADRE-01 to CADRE-10)
  // ==========================================
  'CADRE-01': {
    code: 'CADRE-01',
    friendlyName: 'Full Professor Workload Cap (Max 12h/wk)',
    shortSummary: 'AICTE statutory ceiling for Professors: max 12 teaching contact hours/wk.',
    plainDescription: 'Caps Full Professors at 12 teaching hours/wk to ensure adequate time for research and doctoral guidance.',
    whyItMatters: 'Complies with AICTE research faculty workload regulations.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Professor', 'Max 12h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 12} hrs/week` },
      { label: 'Rank', value: p.cadre || 'Professor' },
    ],
  },
  'CADRE-02': {
    code: 'CADRE-02',
    friendlyName: 'Associate Professor Workload Cap (Max 14h/wk)',
    shortSummary: 'AICTE ceiling for Associate Professors: max 14 teaching hours/wk.',
    plainDescription: 'Caps Associate Professors at 14 teaching contact hours/week, balancing lectures with research projects.',
    whyItMatters: 'Statutory AICTE teaching workload limit.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Assoc Professor', 'Max 14h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 14} hrs/week` },
      { label: 'Rank', value: p.cadre || 'Associate Professor' },
    ],
  },
  'CADRE-03': {
    code: 'CADRE-03',
    friendlyName: 'Assistant Professor Workload Cap (Max 16h/wk)',
    shortSummary: 'AICTE ceiling for Assistant Professors: max 16 teaching hours/wk.',
    plainDescription: 'Caps Assistant Professors at 16 teaching hours/week across theory lectures and lab sessions.',
    whyItMatters: 'Statutory AICTE instructional ceiling.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Asst Professor', 'Max 16h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 16} hrs/week` },
      { label: 'Rank', value: p.cadre || 'Assistant Professor' },
    ],
  },
  'CADRE-04': {
    code: 'CADRE-04',
    friendlyName: 'Contract Faculty Workload (18–26h/wk)',
    shortSummary: 'Weekly teaching load range for Contract Faculty: 18 to 26 hours/wk.',
    plainDescription: 'Regulates full-time Contract / Adjunct faculty teaching loads within an operational range of 18 to 26 hours.',
    whyItMatters: 'Ensures contractual teaching commitments are met effectively.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Contract Faculty', '18–26h/wk'],
    formatParams: (p) => [
      { label: 'Range', value: `${p.min_hours ?? 18} – ${p.max_hours ?? 26} hrs/wk` },
      { label: 'Cadre', value: p.cadre || 'Contract Faculty' },
    ],
  },
  'CADRE-05': {
    code: 'CADRE-05',
    friendlyName: 'Teaching Associate Cap (Max 18h/wk)',
    shortSummary: 'Teaching Associates maximum weekly load: 18 contact hours/wk.',
    plainDescription: 'Limits Teaching Associates to 18 hours/week dedicated to laboratory instruction and tutorials.',
    whyItMatters: 'Maintains balanced workload for junior academic staff.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Teaching Associate', 'Max 18h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 18} hrs/week` },
      { label: 'Cadre', value: p.cadre || 'Teaching Associate' },
    ],
  },
  'CADRE-06': {
    code: 'CADRE-06',
    friendlyName: 'Teaching Assistant Practical Cap (Max 20h/wk)',
    shortSummary: 'Teaching Assistants maximum weekly practical load: 20 contact hours/wk.',
    plainDescription: 'Allows postgraduate Teaching Assistants up to 20 contact hours of practical lab supervision per week.',
    whyItMatters: 'Supports smooth lab conduction while leaving time for graduate coursework.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Teaching Assistant', 'Max 20h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 20} hrs/week` },
      { label: 'Cadre', value: p.cadre || 'Teaching Assistant' },
    ],
  },
  'CADRE-07': {
    code: 'CADRE-07',
    friendlyName: 'University Dean Administrative Relief (Max 6h/wk)',
    shortSummary: 'Deans receive significant administrative relief: max 6 teaching hours/wk.',
    plainDescription: 'Caps University Deans at 6 contact hours per week to accommodate high-level executive and administrative leadership duties.',
    whyItMatters: 'Protects executive leadership availability for university operations.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Dean', 'Admin Relief', 'Max 6h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 6} hrs/week` },
      { label: 'Cadre', value: p.cadre || 'Dean' },
    ],
  },
  'CADRE-08': {
    code: 'CADRE-08',
    friendlyName: 'Associate Dean Administrative Relief (Max 6h/wk)',
    shortSummary: 'Associate Deans maximum weekly teaching load: 6 contact hours/wk.',
    plainDescription: 'Caps Associate Deans at 6 contact hours per week to support institutional coordination and student affairs.',
    whyItMatters: 'Protects operational administration time for associate deans.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Associate Dean', 'Max 6h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 6} hrs/week` },
      { label: 'Cadre', value: p.cadre || 'Associate Dean' },
    ],
  },
  'CADRE-09': {
    code: 'CADRE-09',
    friendlyName: 'Head of Department (HoD) Relief Cap (Max 10h/wk)',
    shortSummary: 'Department heads administrative relief cap: max 10 teaching hours/wk.',
    plainDescription: 'Caps HoDs at 10 contact hours per week so they can manage department faculty, accreditation, and student needs.',
    whyItMatters: 'Ensures the Department Head has adequate time for department administration.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['HoD', 'Admin Relief', 'Max 10h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 10} hrs/week` },
      { label: 'Cadre', value: p.cadre || 'Head of Department' },
    ],
  },
  'CADRE-10': {
    code: 'CADRE-10',
    friendlyName: 'Academic Cluster Lead / Chair Cap (Max 14h/wk)',
    shortSummary: 'Academic cluster leads maximum weekly teaching load: 14 hours/wk.',
    plainDescription: 'Caps curriculum cluster coordinators and senior professors at 14 hours per week.',
    whyItMatters: 'Allocates time for curriculum design and lab maintenance coordination.',
    domainId: 'FACULTY',
    categoryLabel: 'Faculty Workload',
    tags: ['Academic Lead', 'Max 14h/wk'],
    formatParams: (p) => [
      { label: 'Max Hours', value: `${p.max_hours_per_week ?? 14} hrs/week` },
      { label: 'Cadre', value: p.cadre || 'Academic Lead' },
    ],
  },

  // ==========================================
  // SECTION QUOTAS (QUOTA-01 to QUOTA-05)
  // ==========================================
  'QUOTA-01': {
    code: 'QUOTA-01',
    friendlyName: '2nd Year Student Weekly Load (36h/wk, Max 6/day)',
    shortSummary: '2nd Year sections have exactly 36 teaching slots/week (6 per day).',
    plainDescription: 'Enforces a strict cap of 36 periods per week (6 slots daily) for sophomore students.',
    whyItMatters: 'Prevents 2nd-year academic overload while providing a solid core foundation.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['Sophomore', '36h/wk', 'Max 6/day'],
    formatParams: (p) => [
      { label: 'Weekly Quota', value: `${p.weekly_quota ?? 36} slots` },
      { label: 'Daily Cap', value: `${p.daily_cap ?? 6} slots/day` },
    ],
  },
  'QUOTA-02': {
    code: 'QUOTA-02',
    friendlyName: '3rd Year Student Weekly Load (45h/wk, Max 8/day)',
    shortSummary: '3rd Year sections have exactly 45 teaching slots/week (up to 8/day).',
    plainDescription: 'Accommodates intensive junior-year curriculum with advanced labs and electives.',
    whyItMatters: 'Covers comprehensive pre-final year engineering specializations.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['Junior Year', '45h/wk', 'Max 8/day'],
    formatParams: (p) => [
      { label: 'Weekly Quota', value: `${p.weekly_quota ?? 45} slots` },
      { label: 'Daily Cap', value: `${p.daily_cap ?? 8} slots/day` },
    ],
  },
  'QUOTA-03': {
    code: 'QUOTA-03',
    friendlyName: '4th Year Student Weekly Load (39h/wk, Max 7/day)',
    shortSummary: '4th Year sections have exactly 39 teaching slots/week (up to 7/day).',
    plainDescription: 'Enforces 39 periods per week for senior students, balancing capstone projects and placement prep.',
    whyItMatters: 'Leaves appropriate project and placement interview time for final-year students.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['Senior Year', '39h/wk', 'Max 7/day'],
    formatParams: (p) => [
      { label: 'Weekly Quota', value: `${p.weekly_quota ?? 39} slots` },
      { label: 'Daily Cap', value: `${p.daily_cap ?? 7} slots/day` },
    ],
  },
  'QUOTA-04': {
    code: 'QUOTA-04',
    friendlyName: '2nd Year Mid-Week Library Hour (1h/wk)',
    shortSummary: 'Year 2 sections receive exactly 1 Library slot/week (Wed P3-P5).',
    plainDescription: 'Mandatory single-hour library study slot placed on Wednesday mid-day for 2nd-year sections.',
    whyItMatters: 'Provides quiet research and reference book reading time.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['Year 2', 'Library Slot'],
    formatParams: (p) => [
      { label: 'Allowed Window', value: `${p.day || 'WED'} P${p.allowed_periods ? p.allowed_periods.join(', P') : '3, P4, P5'}` },
    ],
  },
  'QUOTA-05': {
    code: 'QUOTA-05',
    friendlyName: '3rd & 4th Year Zero-Library Policy',
    shortSummary: '3rd and 4th Year cohorts do not receive scheduled library slots (0h).',
    plainDescription: 'Reflects that upperclassmen carry full project, lab, and elective commitments in place of general library periods.',
    whyItMatters: 'Conserves timetable hours for advanced technical laboratories.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['Upperclassmen', 'Zero Library'],
    formatParams: (p) => [
      { label: 'Assigned Library', value: `${p.slots_per_week ?? 0} hrs/week` },
    ],
  },

  // ==========================================
  // VENUES & CAMPUS POLICIES (VENUE-01 to VENUE-05)
  // ==========================================
  'VENUE-01': {
    code: 'VENUE-01',
    friendlyName: '24 Classrooms: Dedicated to Theory Lectures',
    shortSummary: '24 designated classrooms reserved exclusively for Theory & Tutorials.',
    plainDescription: 'Allocates standard lecture classrooms strictly for theoretical lectures and mathematics tutorials.',
    whyItMatters: 'Prevents labs from occupying general classrooms lacking computers.',
    domainId: 'VENUES',
    categoryLabel: 'Venues & Rooms',
    tags: ['Classrooms', 'Theory Only'],
    formatParams: (p) => [
      { label: 'Classroom Count', value: `${p.total_classrooms ?? 24} rooms` },
      { label: 'Room Types', value: p.room_types ? p.room_types.join(', ') : 'classroom, lecture_hall' },
    ],
  },
  'VENUE-02': {
    code: 'VENUE-02',
    friendlyName: '12 Computer Labs: Practical Hands-On Sessions',
    shortSummary: '12 New Block Computer Labs (NB604..NB217) reserved for practical coding.',
    plainDescription: 'Reserves 12 fully equipped computer laboratories in New Block for programming and database labs.',
    whyItMatters: 'Guarantees dedicated desktop stations for every student during practical sessions.',
    domainId: 'VENUES',
    categoryLabel: 'Venues & Rooms',
    tags: ['Computer Labs', 'Configured Per Institution'],
    formatParams: (p) => [
      { label: 'Lab Count', value: `${p.total_labs ?? 'Per institution config'} computer labs` },
    ],
  },
  'VENUE-03': {
    code: 'VENUE-03',
    friendlyName: 'High-Performance GPU-Capable Labs (AI & Deep Learning)',
    shortSummary: 'Configured GPU-capable labs reserved for GPU-required courses and practicals.',
    plainDescription: 'Protects specialized GPU-accelerated computing labs when enabled in an institution’s room catalog.',
    whyItMatters: 'Prevents non-GPU courses from occupying scarce GPU workstations when hardware-accelerated labs are configured.',
    domainId: 'VENUES',
    categoryLabel: 'Venues & Rooms',
    tags: ['GPU Labs', 'Configured Per Institution'],
    formatParams: (p) => [
      { label: 'GPU-Capable Labs', value: Array.isArray(p.gpu_labs) && p.gpu_labs.length ? p.gpu_labs.join(', ') : 'Per institution room config' },
    ],
  },
  'VENUE-04': {
    code: 'VENUE-04',
    friendlyName: 'Capstone & Project Labs (Configured Per Institution)',
    shortSummary: 'Dedicated project/capstone labs configured in the room catalog (hardware capabilities come from room metadata).',
    plainDescription: 'Reserves dedicated project labs for senior students to develop team software and hardware prototypes. GPU eligibility is governed strictly by each room’s gpu_capable flag.',
    whyItMatters: 'Provides stable team development environments for capstone teams without assuming unverified hardware.',
    domainId: 'VENUES',
    categoryLabel: 'Venues & Rooms',
    tags: ['Capstone', 'Project Labs'],
    formatParams: (p) => [
      { label: 'Project Labs', value: Array.isArray(p.project_labs) && p.project_labs.length ? p.project_labs.join(', ') : 'Per institution room config' },
    ],
  },
  'VENUE-05': {
    code: 'VENUE-05',
    friendlyName: 'Campus Building Zoning (70%+ Same Block)',
    shortSummary: 'At least 70% of each section’s classes must remain in one building block.',
    plainDescription: 'Soft constraint aiming to keep students localized within New Block or Applied Facilities throughout each day.',
    whyItMatters: 'Reduces campus fatigue and avoids delays caused by running between buildings.',
    domainId: 'VENUES',
    categoryLabel: 'Venues & Rooms',
    tags: ['Campus Zoning', 'Localization'],
    formatParams: (p) => [
      { label: 'Zoning Target', value: `${p.target_zero_transit_pct ?? 70}% same building` },
    ],
  },

  // ==========================================
  // COURSE TYPOLOGIES (TYPO-01 to TYPO-05)
  // ==========================================
  'TYPO-01': {
    code: 'TYPO-01',
    friendlyName: '4-Credit Comprehensive Lab Course (6h/wk: 2L+2T+2P)',
    shortSummary: '6 contact hours/wk: Data Structures, DBMS, Object-Oriented Programming.',
    plainDescription: 'Core foundation subjects requiring 2 lecture hours, 2 tutorial hours, and a 2-hour continuous practical lab.',
    whyItMatters: 'Ensures fundamental programming subjects receive full hands-on lab time.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['4 Credits', '6 Hours/Wk', 'Core Lab'],
    formatParams: (p) => [
      { label: 'Structure', value: p.structure || '2L + 2T + 2P' },
      { label: 'Contact Hours', value: `${p.contact_hours ?? 6} hrs/week` },
      { label: 'Credits', value: `${p.credits ?? 4} credits` },
    ],
  },
  'TYPO-02': {
    code: 'TYPO-02',
    friendlyName: '4-Credit Applied Course (5h/wk: 3L+0T+2P)',
    shortSummary: '5 contact hours/wk: Deep Learning, Computer Networks, Computer Vision.',
    plainDescription: 'Applied engineering courses comprising 3 lecture hours and 2 lab hours per week.',
    whyItMatters: 'Fulfills applied technology syllabus structures.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['4 Credits', '5 Hours/Wk', 'Applied'],
    formatParams: (p) => [
      { label: 'Structure', value: p.structure || '3L + 0T + 2P' },
      { label: 'Contact Hours', value: `${p.contact_hours ?? 5} hrs/week` },
      { label: 'Credits', value: `${p.credits ?? 4} credits` },
    ],
  },
  'TYPO-03': {
    code: 'TYPO-03',
    friendlyName: '3-Credit Theory & Math Course (4h/wk: 2L+2T+0P)',
    shortSummary: '4 contact hours/wk: Discrete Math, Theory of Computation, Algorithms.',
    plainDescription: 'Pure mathematical and theoretical computing courses requiring 2 lectures and 2 problem tutorials weekly.',
    whyItMatters: 'Provides classroom time for rigorous mathematical problem solving.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['3 Credits', '4 Hours/Wk', 'Theory'],
    formatParams: (p) => [
      { label: 'Structure', value: p.structure || '2L + 2T + 0P' },
      { label: 'Contact Hours', value: `${p.contact_hours ?? 4} hrs/week` },
      { label: 'Credits', value: `${p.credits ?? 3} credits` },
    ],
  },
  'TYPO-04': {
    code: 'TYPO-04',
    friendlyName: '2-Credit Analytical Course (3h/wk: 1L+2T+0P)',
    shortSummary: '3 contact hours/wk: Quantitative Aptitude & Logical Reasoning.',
    plainDescription: 'Analytical and campus placement readiness courses (Quantitative Aptitude, Verbal Ability, Reasoning).',
    whyItMatters: 'Essential training for national competitive exams and campus placements.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['2 Credits', '3 Hours/Wk', 'Aptitude'],
    formatParams: (p) => [
      { label: 'Structure', value: p.structure || '1L + 2T + 0P' },
      { label: 'Contact Hours', value: `${p.contact_hours ?? 3} hrs/week` },
      { label: 'Credits', value: `${p.credits ?? 2} credits` },
    ],
  },
  'TYPO-05': {
    code: 'TYPO-05',
    friendlyName: '1-Credit Experiential Course (2h/wk: 0L+2P)',
    shortSummary: '2 contact hours/wk: Innovation (IIC), Interdisciplinary Projects (IDP).',
    plainDescription: 'Micro experiential learning courses, environmental science, and industry innovation challenges.',
    whyItMatters: 'Encourages multidisciplinary team projects and community innovation.',
    domainId: 'STUDENT_QUOTAS',
    categoryLabel: 'Student Quotas',
    tags: ['1 Credit', '2 Hours/Wk', 'Projects'],
    formatParams: (p) => [
      { label: 'Structure', value: p.structure || '0L + 2T/P' },
      { label: 'Contact Hours', value: `${p.contact_hours ?? 2} hrs/week` },
      { label: 'Credits', value: `${p.credits ?? 1} credit` },
    ],
  },
};

/**
 * Returns the human metadata for a given rule code.
 * Falls back to clean defaults for custom user-created rules.
 */
export function getRuleMetadata(
  code: string,
  isCustom = false,
  ruleItem?: { name?: string; description?: string; parameters?: Record<string, any> }
): RuleMetadata {
  if (RULE_METADATA_MAP[code]) {
    return RULE_METADATA_MAP[code];
  }

  const params = ruleItem?.parameters || {};
  const kind = typeof params.kind === 'string' ? params.kind : '';
  const CUSTOM_KIND_TITLES: Record<string, string> = {
    pin_slot: 'Pinned Fixed Slot Rule',
    ban_slot: 'Blocked Time Slot Rule',
    prefer_slot: 'Preferred Time Slot Goal',
    avoid_slot: 'Avoid Time Slot Goal',
    ban_day: 'Full-Day Exclusion Rule',
    prefer_day: 'Preferred Weekday Goal',
    time_window: 'Allowed Time Window Rule',
    ban_faculty_slot: 'Faculty Slot Block',
    faculty_allowed_sections: 'Faculty Section Restriction',
    require_room_code: 'Allowed Rooms Restriction',
    prefer_room_code: 'Preferred Rooms Goal',
    require_room_type: 'Required Venue Type Rule',
    require_building: 'Campus Building Restriction',
    minimum_room_capacity: 'Minimum Room Capacity Rule',
    max_daily_periods: 'Daily Period Cap Rule',
  };

  // Fallback for custom rules or unknown codes
  return {
    code,
    friendlyName: isCustom ? (ruleItem?.name || CUSTOM_KIND_TITLES[kind] || `Custom Rule: ${code}`) : code,
    shortSummary: isCustom
      ? (ruleItem?.description || CUSTOM_KIND_TITLES[kind] || 'User-defined institutional constraint.')
      : 'University constraint specification.',
    plainDescription: isCustom
      ? (ruleItem?.description || 'Custom institutional rule enforced across CP-SAT solver and ConflictChecker audit.')
      : 'Evaluated by Google OR-Tools CP-SAT solver and mathematical conflict validator.',
    whyItMatters: isCustom
      ? 'Enforces custom department scheduling requirements in every timetable generation run.'
      : 'Maintains timetable feasibility and institutional governance.',
    domainId: isCustom ? 'CUSTOM' : 'INVARIANTS',
    categoryLabel: isCustom ? (CUSTOM_KIND_TITLES[kind] || 'Custom Rule') : 'General Rule',
    tags: isCustom ? ['User Created', ...(kind ? [kind] : ['Custom'])] : [],
    formatParams: (p: Record<string, any>) => {
      const pills: { label: string; value: string }[] = [];
      if (p.kind) pills.push({ label: 'Action', value: String(p.kind) });
      if (p.day) pills.push({ label: 'Day', value: String(p.day) });
      if (p.period !== undefined) pills.push({ label: 'Period', value: `P${p.period}` });
      if (Array.isArray(p.allowed_days) && p.allowed_days.length) pills.push({ label: 'Days', value: p.allowed_days.join(', ') });
      if (Array.isArray(p.allowed_periods) && p.allowed_periods.length) pills.push({ label: 'Periods', value: p.allowed_periods.map((n: any) => `P${n}`).join(', ') });
      if (p.section) pills.push({ label: 'Section', value: String(p.section) });
      if (p.year_level) pills.push({ label: 'Year', value: `Year ${p.year_level}` });
      if (p.subject_code) pills.push({ label: 'Subject', value: String(p.subject_code) });
      if (p.subject_type) pills.push({ label: 'Type', value: String(p.subject_type) });
      if (p.faculty_name) pills.push({ label: 'Faculty', value: String(p.faculty_name) });
      if (Array.isArray(p.allowed_sections) && p.allowed_sections.length) pills.push({ label: 'Allowed Sections', value: p.allowed_sections.join(', ') });
      if (p.room_code) pills.push({ label: 'Room', value: String(p.room_code) });
      if (Array.isArray(p.allowed_rooms) && p.allowed_rooms.length) pills.push({ label: 'Rooms', value: p.allowed_rooms.join(', ') });
      if (Array.isArray(p.allowed_buildings) && p.allowed_buildings.length) pills.push({ label: 'Buildings', value: p.allowed_buildings.join(', ') });
      if (p.room_type) pills.push({ label: 'Room Type', value: String(p.room_type) });
      if (p.minimum_capacity !== undefined) pills.push({ label: 'Min Seats', value: String(p.minimum_capacity) });
      if (p.max_periods !== undefined) pills.push({ label: 'Max/Day', value: `${p.max_periods}h` });
      return pills;
    },
  };
}
