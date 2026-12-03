import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  getSectionProfiles: vi.fn(),
  getRoomProfiles: vi.fn(),
  getCalendarShifts: vi.fn(),
  getCampuses: vi.fn(),
  getBuildings: vi.fn(),
  upsertSectionProfile: vi.fn(),
  upsertRoomProfile: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ timetableApi: apiMocks }));

import { ShiftProfileEditor } from "../ShiftProfileEditor";

let sectionProfiles: Array<Record<string, unknown>>;
let roomProfiles: Array<Record<string, unknown>>;

const shifts = [
  { id: 10, code: "MORNING", academic_year_id: 20, start_time: "08:00:00", end_time: "13:00:00", is_active: true },
  { id: 11, code: "EVENING", academic_year_id: 20, start_time: "14:00:00", end_time: "19:00:00", is_active: true },
];

function renderEditor() {
  return render(<ShiftProfileEditor
    academicYearId={20}
    academicYearLabel="2026–27 · Semester 1"
    sectionList={[{ id: 1, name: "CSE-A", academic_year_id: 20, strength: 60 }]}
    roomList={[{ id: 2, code: "R201", capacity: 60 }]}
  />);
}

describe("ShiftProfileEditor", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sectionProfiles = [{ section_id: 1, shift_code: "MORNING", campus_id: 3, program_id: 4, regulation_id: 5 }];
    roomProfiles = [{ room_id: 2, allowed_shift_codes: ["MORNING"], campus_id: 3, building_id: 6, equipment_tags: ["PROJECTOR"], is_ada_accessible: true }];
    apiMocks.getSectionProfiles.mockImplementation(async () => ({ data: sectionProfiles }));
    apiMocks.getRoomProfiles.mockImplementation(async () => ({ data: roomProfiles }));
    apiMocks.getCalendarShifts.mockImplementation(async (yearId?: number) => ({ data: yearId ? shifts : [...shifts, { ...shifts[0], id: 12, academic_year_id: 21 }] }));
    apiMocks.getCampuses.mockResolvedValue({ data: [
      { id: 3, code: "NORTH", name: "North Campus", is_default: true, is_active: true },
      { id: 7, code: "SOUTH", name: "South Campus", is_default: false, is_active: true },
    ] });
    apiMocks.getBuildings.mockResolvedValue({ data: [
      { id: 6, campus_id: 3, code: "N1", name: "North Block", floors_count: 3, is_active: true },
      { id: 9, campus_id: 7, code: "S1", name: "South Block", floors_count: 2, is_active: true },
    ] });
    apiMocks.upsertSectionProfile.mockImplementation(async (_id: number, payload: Record<string, unknown>) => {
      sectionProfiles = [payload];
      return { data: payload };
    });
    apiMocks.upsertRoomProfile.mockImplementation(async (_id: number, payload: Record<string, unknown>) => {
      roomProfiles = [payload];
      return { data: payload };
    });
  });

  it("loads a section shift and saves a change using registered choices", async () => {
    renderEditor();

    await waitFor(() => expect(screen.getByLabelText("Section shift")).toHaveValue("MORNING"));
    expect(apiMocks.getCalendarShifts).toHaveBeenCalledWith(20);

    fireEvent.change(screen.getByLabelText("Section shift"), { target: { value: "EVENING" } });
    fireEvent.click(screen.getByRole("button", { name: "Save section shift" }));

    await waitFor(() => expect(apiMocks.upsertSectionProfile).toHaveBeenCalledWith(1, {
      section_id: 1,
      campus_id: 3,
      program_id: 4,
      regulation_id: 5,
      shift_code: "EVENING",
    }));
    await waitFor(() => expect(screen.getByLabelText("Section shift")).toHaveValue("EVENING"));
    expect(screen.getByRole("status")).toHaveTextContent(/Saved CSE-A on the EVENING shift/);
  });

  it("reads and saves room shift access while retaining other room profile fields", async () => {
    renderEditor();

    await waitFor(() => expect(screen.getByRole("checkbox", { name: "MORNING" })).toBeChecked());
    expect(screen.getByLabelText("Available on all registered shifts")).not.toBeChecked();

    fireEvent.click(screen.getByRole("checkbox", { name: "EVENING" }));
    fireEvent.click(screen.getByRole("button", { name: "Save room access" }));

    await waitFor(() => expect(apiMocks.upsertRoomProfile).toHaveBeenCalledWith(2, {
      room_id: 2,
      campus_id: 3,
      building_id: 6,
      equipment_tags: ["PROJECTOR"],
      is_ada_accessible: true,
      allowed_shift_codes: ["EVENING", "MORNING"],
    }));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "EVENING" })).toBeChecked());

    fireEvent.click(screen.getByRole("button", { name: "Reload profiles" }));
    await waitFor(() => expect(apiMocks.getRoomProfiles).toHaveBeenCalledTimes(3));
    expect(screen.getByRole("checkbox", { name: "MORNING" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "EVENING" })).toBeChecked();
  });

  it("edits and reloads room campus, building, equipment, and accessibility metadata", async () => {
    renderEditor();

    await waitFor(() => expect(screen.getByLabelText("Campus")).toHaveValue("3"));
    expect(screen.getByLabelText("Building")).toHaveValue("6");
    expect(screen.getByPlaceholderText("e.g. FPGA, GPU, PROJECTOR")).toHaveValue("PROJECTOR");
    expect(screen.getByRole("checkbox", { name: "ADA accessible" })).toBeChecked();

    fireEvent.change(screen.getByLabelText("Campus"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Building"), { target: { value: "9" } });
    fireEvent.change(screen.getByPlaceholderText("e.g. FPGA, GPU, PROJECTOR"), { target: { value: "FPGA, GPU" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "ADA accessible" }));
    fireEvent.click(screen.getByRole("button", { name: "Save room access" }));

    await waitFor(() => expect(apiMocks.upsertRoomProfile).toHaveBeenLastCalledWith(2, {
      room_id: 2,
      campus_id: 7,
      building_id: 9,
      equipment_tags: ["FPGA", "GPU"],
      is_ada_accessible: false,
      allowed_shift_codes: ["MORNING"],
    }));
    await waitFor(() => expect(screen.getByLabelText("Campus")).toHaveValue("7"));
    expect(screen.getByLabelText("Building")).toHaveValue("9");
    expect(screen.getByRole("checkbox", { name: "ADA accessible" })).not.toBeChecked();
  });
});
