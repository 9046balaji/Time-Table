/**
 * VFSTR ACSE Dynamic Venue Formatters
 * 
 * 100% database-driven formatters. No hardcoded room codes or venue dictionaries.
 * Formats room metadata directly from PostgreSQL rooms table columns:
 * (code, room_type, capacity, floor, block, gpu_capable, is_available, utilization_pct, occupied_slots, aliases).
 */

import { Room } from '@/lib/types';

export interface DynamicVenueDisplay {
  code: string;
  name: string;
  block: string;
  floor: string;
  floorLabel: string;
  capacity: number;
  roomType: string;
  typeLabel: string;
  gpuCapable: boolean;
  isAvailable: boolean;
  occupiedSlots: number;
  utilizationPct: number;
  aliases: string[];
  features: string[];
  description: string;
}

/**
 * Returns human-readable label for room type from database room_type string.
 */
function formatRoomType(roomType?: string, gpuCapable?: boolean): string {
  if (gpuCapable || roomType === 'gpu_lab') return 'GPU AI Lab';
  if (roomType === 'computer_lab') return 'Computer Lab';
  if (roomType === 'project_room') return 'Project Lab';
  if (roomType === 'classroom') return 'Classroom';
  if (roomType === 'seminar_hall') return 'Seminar Hall';
  if (!roomType) return 'Unspecified';
  return roomType.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

/**
 * Formats floor column from database (e.g. "6", "5", "AFTF", "2") into a display label.
 */
function formatFloor(floor?: string | number): string {
  if (!floor && floor !== 0) return '';
  const fStr = String(floor).trim();
  if (!fStr) return '';
  if (fStr.toUpperCase().startsWith('FLOOR')) return fStr;
  return `Floor ${fStr}`;
}

/**
 * Normalizes room code for consistent comparison without hardcoding.
 */
export function normalizeRoomCodeKey(input: any): string {
  if (!input) return '';
  const str = typeof input === 'string' ? input : String(input?.code || input?.room_code || input?.name || '');
  return str.trim().toUpperCase().replace(/^(NB|ROOM|LAB)[-_\s]*/i, '');
}

/**
 * Derives dynamic presentation properties purely from the database Room entity.
 * ZERO hardcoded room dictionaries.
 */
function getDynamicVenueDisplay(room: Partial<Room> | any): DynamicVenueDisplay {
  const code = String(room?.code || room?.room_code || room?.name || room || '').trim();
  const rawType = String(room?.room_type || room?.type || '').toLowerCase();
  const isGpu = Boolean(room?.gpu_capable || rawType === 'gpu_lab');
  const floor = room?.floor !== undefined && room?.floor !== null ? String(room.floor) : '';
  const block = String(room?.block || '').trim() || 'Unspecified';
  const rawCapacity = Number(room?.capacity);
  const capacity = Number.isFinite(rawCapacity) && rawCapacity > 0 ? rawCapacity : 0;
  const isAvailable = room?.is_available !== false;
  const occupiedSlots = Number(room?.occupied_slots || 0);
  const utilizationPct = Number(room?.utilization_pct || 0);
  const aliases = Array.isArray(room?.aliases) ? room.aliases : [];

  // Derive dynamic feature chips from real database attributes
  const features: string[] = [];
  if (isGpu) {
    features.push('NVIDIA GPU Compute');
    features.push('AI / Deep Learning');
  } else if (rawType === 'computer_lab') {
    features.push('Desktop Workstations');
    features.push('Gigabit LAN');
  } else if (rawType === 'project_room') {
    features.push('Project Workstations');
    features.push('Collaborative Desks');
  } else if (rawType === 'classroom') {
    features.push('Lecture Seating');
  }

  if (capacity > 0) {
    features.push(`${capacity} Capacity`);
  }

  if (floor) {
    features.push(formatFloor(floor));
  }

  // Derive dynamic description purely from database fields
  const capLabel = capacity > 0 ? `${capacity} seats` : 'capacity unspecified';
  const description = isGpu
    ? `GPU Laboratory (${capLabel}, ${block})`
    : rawType === 'computer_lab'
    ? `Computer Laboratory (${capLabel}, ${block})`
    : rawType === 'project_room'
    ? `Project Room (${capLabel}, ${block})`
    : rawType === 'classroom'
    ? `Classroom Venue (${capLabel}, ${block})`
    : `Venue (${capLabel}, ${block})`;

  return {
    code,
    name: `Room ${code}`,
    block,
    floor,
    floorLabel: formatFloor(floor),
    capacity,
    roomType: rawType,
    typeLabel: formatRoomType(rawType, isGpu),
    gpuCapable: isGpu,
    isAvailable,
    occupiedSlots,
    utilizationPct,
    aliases,
    features,
    description,
  };
}

/**
 * Backward-compatible alias for getDynamicVenueDisplay
 */
export const getVenueEnrichedMetadata = getDynamicVenueDisplay;
