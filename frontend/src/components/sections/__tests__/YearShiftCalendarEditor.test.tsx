import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  getCalendarShifts: vi.fn(),
  getPeriodConfigs: vi.fn(),
  replacePeriodConfigCalendar: vi.fn(),
  generateTimeGridFromPreset: vi.fn(),
  updateCalendarShift: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ timetableApi: apiMocks }));

import { YearShiftCalendarEditor } from "../YearShiftCalendarEditor";

function teachingRows(day: string, count: number, startHour = 8, startMinute = 0, duration = 50) {
  return Array.from({ length: count }, (_, index) => {
    const start = startHour * 60 + startMinute + index * duration;
    const end = start + duration;
    const format = (minutes: number) => `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:00`;
    return {
      day,
      period: index + 1,
      start_time: format(start),
      end_time: format(end),
      duration_minutes: duration,
      is_blocked: false,
    };
  });
}

describe("YearShiftCalendarEditor shift selection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.getCalendarShifts.mockResolvedValue({ data: [
      { id: 1, code: "MORNING", name: "Morning Shift", academic_year_id: 20, start_time: "08:00:00", end_time: "13:00:00", is_default: true, is_active: true },
      { id: 2, code: "EVENING", name: "Evening Shift", academic_year_id: 20, start_time: "14:00:00", end_time: "19:00:00", is_default: false, is_active: true },
    ] });
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      ...teachingRows("MON", 1),
    ] });
    apiMocks.replacePeriodConfigCalendar.mockResolvedValue({ data: [] });
    apiMocks.generateTimeGridFromPreset.mockResolvedValue({ data: { created_period_configs: 36 } });
    apiMocks.updateCalendarShift.mockResolvedValue({ data: {
      id: 1, code: "MORNING", name: "Morning Shift A", academic_year_id: 20,
      start_time: "08:00:00", end_time: "13:00:00", is_default: true, is_active: true,
    } });
  });

  it("selects a registered shift and makes new shift creation explicit", async () => {
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    const shiftSelect = await screen.findByRole("combobox", { name: "Calendar shift" });
    await waitFor(() => expect(shiftSelect).toHaveValue("MORNING"));
    expect(screen.getByText(/Matching saved periods keep their IDs/)).toBeInTheDocument();
    expect(screen.queryByText(/Saving replaces this shift’s calendar/)).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "New shift code" })).not.toBeInTheDocument();

    fireEvent.change(shiftSelect, { target: { value: "EVENING" } });
    await waitFor(() => expect(apiMocks.getPeriodConfigs).toHaveBeenLastCalledWith("EVENING", 20));

    fireEvent.change(shiftSelect, { target: { value: "__CREATE_SHIFT__" } });
    expect(await screen.findByRole("textbox", { name: "New shift code" })).toBeInTheDocument();
    expect(screen.getByText("Saving this calendar registers the shift for 2026–27.")).toBeInTheDocument();
  });

  it("forwards the entered name when creating a shift from the preset editor", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    fireEvent.change(await screen.findByRole("combobox", { name: "Calendar shift" }), { target: { value: "__CREATE_SHIFT__" } });
    fireEvent.change(await screen.findByRole("textbox", { name: "New shift code" }), { target: { value: "EVENING" } });
    fireEvent.change(screen.getByRole("textbox", { name: "New shift name" }), { target: { value: "Late Classes" } });
    await waitFor(() => expect(apiMocks.getPeriodConfigs).toHaveBeenLastCalledWith("EVENING", 20));

    fireEvent.click(await screen.findByRole("button", { name: "Start a new calendar from these values" }));
    fireEvent.click(screen.getByRole("button", { name: "Create year and shift calendar" }));
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalledOnce());
    expect(apiMocks.generateTimeGridFromPreset.mock.calls[0][0]).toMatchObject({
      academic_year_id: 20,
      shift_code: "EVENING",
      shift_name: "Late Classes",
      expected_working_days: ["MON", "TUE", "WED", "THU", "FRI"],
      expected_periods_by_day: {
        MON: [1, 2, 3, 4, 5, 6, 7],
        TUE: [1, 2, 3, 4, 5, 6, 7],
        WED: [1, 2, 3, 4, 5, 6, 7],
        THU: [1, 2, 3, 4, 5, 6, 7],
        FRI: [1, 2, 3, 4, 5, 6, 7],
      },
    });
  });

  it("reads and saves different teaching-period counts for each weekday", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      ...teachingRows("MON", 7),
      ...teachingRows("TUE", 4),
    ] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByRole("spinbutton", { name: "MON teaching periods" })).toHaveValue(7);
      expect(screen.getByRole("spinbutton", { name: "TUE teaching periods" })).toHaveValue(4);
    });
    await waitFor(() => expect(screen.getByRole("spinbutton", { name: "TUE teaching periods" })).toBeEnabled());

    fireEvent.click(screen.getByRole("button", { name: /Add break/i }));
    const afterPeriod = screen.getByRole("spinbutton", { name: "After period" });
    expect(afterPeriod).toHaveAttribute("max", "4");
    fireEvent.change(afterPeriod, { target: { value: "4" } });
    fireEvent.change(screen.getByRole("spinbutton", { name: "TUE teaching periods" }), { target: { value: "5" } });
    expect(afterPeriod).toHaveValue(4);

    const saveButton = screen.getByRole("button", { name: /Save year and shift calendar/i });
    await waitFor(() => expect(saveButton).toBeEnabled());
    fireEvent.click(saveButton);
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalled());
    const payload = apiMocks.generateTimeGridFromPreset.mock.calls[0][0];
    expect(payload.per_day_period_caps).toEqual({ MON: 7, TUE: 5 });
    expect(payload.expected_working_days).toEqual(["MON", "TUE"]);
    expect(payload.expected_periods_by_day).toEqual({
      MON: [1, 2, 3, 4, 5, 6, 7],
      TUE: [1, 2, 3, 4, 5],
    });
    expect(payload.breaks[0]).toMatchObject({ after_period: 4, days: ["MON", "TUE"] });
  });

  it("requires explicit confirmation before asking the backend to remove omitted coordinates", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: teachingRows("MON", 4) });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    const periods = await screen.findByRole("spinbutton", { name: "MON teaching periods" });
    await waitFor(() => expect(periods).toBeEnabled());
    await waitFor(() => expect(periods).toHaveValue(4));
    fireEvent.change(periods, { target: { value: "3" } });

    expect(screen.getByRole("status")).toHaveTextContent("This change would omit saved calendar coordinates");
    expect(screen.getByRole("status")).toHaveTextContent("MON P4");
    expect(screen.getByRole("button", { name: /Save year and shift calendar/i })).toBeDisabled();

    fireEvent.click(screen.getByLabelText(/unused coordinates will be removed/i));
    await waitFor(() => expect(screen.getByRole("button", { name: /Save year and shift calendar/i })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: /Save year and shift calendar/i }));
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalled());
    expect(apiMocks.generateTimeGridFromPreset.mock.calls[0][0]).toMatchObject({
      working_days: ["MON"],
      per_day_period_caps: { MON: 3 },
      replace_existing_shift: true,
    });
  });

  it("edits nonuniform teaching and break clocks and copies inherited rows as one year calendar", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { ...teachingRows("MON", 1)[0], id: 21, academic_year_id: null, slot_label: "P1", interval_type: "TEACHING_PERIOD", block_reason: null },
      { id: 22, academic_year_id: null, day: "MON", period: -1, slot_label: "Tea", start_time: "08:50:00", end_time: "09:05:00", duration_minutes: 15, is_blocked: true, interval_type: "INSTITUTIONAL_BREAK", block_reason: null },
      { id: 23, academic_year_id: null, day: "MON", period: 2, slot_label: "P2", start_time: "09:05:00", end_time: "09:50:00", duration_minutes: 45, is_blocked: false, interval_type: "TEACHING_PERIOD", block_reason: null },
      { ...teachingRows("TUE", 1, 9)[0], id: 24, academic_year_id: null, slot_label: "P1", interval_type: "TEACHING_PERIOD", block_reason: null },
    ] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    expect(await screen.findByText(/cannot represent without changing them/i)).toBeInTheDocument();
    expect(screen.getByLabelText("MON P2 starts")).toHaveValue("09:05");
    expect(screen.getByLabelText("MON Tea interval -1 starts")).toHaveValue("08:50");
    expect(screen.getByText(/Saving creates a complete copy for 2026–27/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save year and shift calendar/i })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("MON P2 starts"), { target: { value: "09:10" } });
    fireEvent.change(screen.getByLabelText("MON Tea interval -1 label"), { target: { value: "Morning tea" } });
    const copyButton = screen.getByRole("button", { name: "Save as this year’s calendar" });
    expect(copyButton).toBeEnabled();
    fireEvent.click(copyButton);
    await waitFor(() => expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledOnce());
    expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledWith({
      academic_year_id: 20,
      shift_id: "MORNING",
      expected_working_days: ["MON", "TUE"],
      expected_periods_by_day: { MON: [1, 2], TUE: [1] },
      rows: [
        expect.objectContaining({ day: "MON", period: 1, start_time: "08:00:00", end_time: "08:50:00" }),
        expect.objectContaining({ day: "MON", period: -1, slot_label: "Morning tea", start_time: "08:50:00", end_time: "09:05:00", is_blocked: true, interval_type: "INSTITUTIONAL_BREAK" }),
        expect.objectContaining({ day: "MON", period: 2, start_time: "09:10", end_time: "09:50:00" }),
        expect.objectContaining({ day: "TUE", period: 1, start_time: "09:00:00", end_time: "09:50:00" }),
      ],
    });
    expect(apiMocks.generateTimeGridFromPreset).not.toHaveBeenCalled();
  });

  it("forces per-period editing when a saved break occurs before the first teaching period", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { id: 25, academic_year_id: 20, day: "MON", period: -1, slot_label: "Morning break", start_time: "08:45:00", end_time: "09:00:00", duration_minutes: 15, is_blocked: true, interval_type: "INSTITUTIONAL_BREAK", block_reason: null },
      { ...teachingRows("MON", 1, 9)[0], id: 26, academic_year_id: 20, slot_label: "P1", interval_type: "TEACHING_PERIOD", block_reason: null },
    ] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    expect(await screen.findByText(/occurs before the first teaching period/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save per-period calendar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save year and shift calendar/i })).not.toBeInTheDocument();
  });

  it("preserves a composite teaching span and a typed transition in the calendar API payload", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { id: 70, academic_year_id: 20, day: "MON", period: 1, slot_label: "P1–P2 LAB", start_time: "08:30:00", end_time: "10:30:00", duration_minutes: 120, coordinate_span: 2, is_blocked: false, interval_type: "TEACHING_PERIOD", block_reason: null },
      { id: 71, academic_year_id: 20, day: "MON", period: -1, slot_label: "TRANSITION 1", start_time: "10:30:00", end_time: "10:50:00", duration_minutes: 20, coordinate_span: 1, is_blocked: true, interval_type: "TRANSITION", block_reason: null },
      { id: 72, academic_year_id: 20, day: "MON", period: 3, slot_label: "P3", start_time: "10:50:00", end_time: "11:40:00", duration_minutes: 50, coordinate_span: 1, is_blocked: false, interval_type: "TEACHING_PERIOD", block_reason: null },
    ] });
    apiMocks.replacePeriodConfigCalendar.mockResolvedValue({ data: [] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    expect(await screen.findByText(/spans multiple coordinates/i)).toBeInTheDocument();
    expect(screen.getByLabelText("MON P1–P2 LAB coordinate span")).toHaveValue(2);
    expect(screen.getByLabelText("MON TRANSITION 1 interval -1 type")).toHaveValue("TRANSITION");

    fireEvent.change(screen.getByLabelText("MON TRANSITION 1 interval -1 label"), { target: { value: "Passing transition" } });
    fireEvent.click(screen.getByRole("button", { name: "Save per-period calendar" }));
    await waitFor(() => expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledOnce());

    const payload = apiMocks.replacePeriodConfigCalendar.mock.calls[0][0];
    expect(payload.rows).toEqual([
      expect.objectContaining({ day: "MON", period: 1, coordinate_span: 2, start_time: "08:30:00", end_time: "10:30:00", is_blocked: false }),
      expect.objectContaining({ day: "MON", period: -1, slot_label: "Passing transition", coordinate_span: 1, is_blocked: true, interval_type: "TRANSITION" }),
      expect.objectContaining({ day: "MON", period: 3, coordinate_span: 1, start_time: "10:50:00", end_time: "11:40:00", is_blocked: false }),
    ]);
    expect(payload.expected_periods_by_day).toEqual({ MON: [1, 3] });
  });

  it("forces per-period editing when a break clock is offset after the final period", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { ...teachingRows("MON", 1, 8)[0], id: 27, academic_year_id: 20, slot_label: "P1", interval_type: "TEACHING_PERIOD", block_reason: null },
      { id: 28, academic_year_id: 20, day: "MON", period: -1, slot_label: "Lunch", start_time: "08:55:00", end_time: "09:10:00", duration_minutes: 15, is_blocked: true, interval_type: "MEAL_INTERVAL", block_reason: null },
    ] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    expect(await screen.findByText(/is not positioned exactly after P1/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save per-period calendar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save year and shift calendar/i })).not.toBeInTheDocument();
    expect(apiMocks.generateTimeGridFromPreset).not.toHaveBeenCalled();
  });

  it("rejects overlapping per-period edits before sending a calendar replacement", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { ...teachingRows("MON", 1)[0], id: 31, academic_year_id: 20 },
      { id: 32, academic_year_id: 20, day: "MON", period: 2, slot_label: "P2", start_time: "08:50:00", end_time: "09:35:00", duration_minutes: 45, is_blocked: false, interval_type: "TEACHING_PERIOD", block_reason: null },
    ] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    fireEvent.change(await screen.findByLabelText("MON P2 starts"), { target: { value: "08:40" } });
    fireEvent.click(screen.getByRole("button", { name: "Save per-period calendar" }));

    expect(await screen.findByRole("alert", {}, { timeout: 5000 })).toHaveTextContent("MON P2 overlaps P1");
    expect(apiMocks.replacePeriodConfigCalendar).not.toHaveBeenCalled();
  });

  it("keeps the edited calendar draft when the atomic save fails", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { ...teachingRows("MON", 1)[0], id: 41, academic_year_id: 20, slot_label: "P1", interval_type: "TEACHING_PERIOD", block_reason: null },
      { id: 42, academic_year_id: 20, day: "MON", period: 2, slot_label: "P2", start_time: "08:50:00", end_time: "09:35:00", duration_minutes: 45, is_blocked: false, interval_type: "TEACHING_PERIOD", block_reason: null },
    ] });
    apiMocks.replacePeriodConfigCalendar.mockRejectedValue(new Error("calendar save rejected"));
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    fireEvent.change(await screen.findByLabelText("MON P2 ends"), { target: { value: "09:40" } });
    fireEvent.click(screen.getByRole("button", { name: "Save per-period calendar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("calendar save rejected");
    expect(screen.getByLabelText("MON P2 ends")).toHaveValue("09:40");
    expect(screen.getByRole("button", { name: "Save per-period calendar" })).toBeEnabled();
    expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledOnce();
  });

  it("authors a new shift calendar from teaching and uniquely keyed blocked intervals in a draft", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [] });
    apiMocks.replacePeriodConfigCalendar.mockResolvedValue({ data: [
      { id: 51, academic_year_id: 20, shift_id: "WEEKEND", day: "SAT", period: 1, slot_label: "P1", start_time: "09:00:00", end_time: "09:50:00", duration_minutes: 50, is_blocked: false, interval_type: "TEACHING_PERIOD" },
    ] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    fireEvent.change(await screen.findByRole("combobox", { name: "Calendar shift" }), { target: { value: "__CREATE_SHIFT__" } });
    fireEvent.change(await screen.findByRole("textbox", { name: "New shift code" }), { target: { value: "WEEKEND" } });
    fireEvent.change(screen.getByRole("textbox", { name: "New shift name" }), { target: { value: "Weekend Teaching" } });
    await waitFor(() => expect(apiMocks.getPeriodConfigs).toHaveBeenLastCalledWith("WEEKEND", 20));

    fireEvent.click(await screen.findByRole("button", { name: "Start a new calendar from these values" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit periods individually" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Day for new interval" }), { target: { value: "SAT" } });
    fireEvent.click(screen.getByRole("button", { name: "Add teaching period" }));
    fireEvent.click(screen.getByRole("button", { name: "Add blocked interval" }));
    fireEvent.click(screen.getByRole("button", { name: "Add blocked interval" }));

    expect(screen.getByLabelText("SAT P1 starts")).toHaveValue("09:00");
    expect(screen.getByLabelText("SAT BREAK interval -1 label")).toHaveValue("BREAK");
    expect(screen.getByLabelText("SAT BREAK interval -1 type")).toHaveValue("INSTITUTIONAL_BREAK");
    expect(apiMocks.replacePeriodConfigCalendar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("SAT BREAK interval -1 label"), { target: { value: "Lunch" } });
    fireEvent.change(screen.getByLabelText("SAT Lunch interval -1 type"), { target: { value: "MEAL_INTERVAL" } });

    fireEvent.change(screen.getByLabelText("SAT P1 ends"), { target: { value: "10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save per-period calendar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("SAT Lunch overlaps P1");
    expect(apiMocks.replacePeriodConfigCalendar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("SAT P1 ends"), { target: { value: "09:50" } });

    fireEvent.click(screen.getByRole("button", { name: "Save per-period calendar" }));
    await waitFor(() => expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledOnce());
    expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledWith({
      academic_year_id: 20,
      shift_id: "WEEKEND",
      create_shift: true,
      shift_name: "Weekend Teaching",
      expected_working_days: ["SAT"],
      expected_periods_by_day: { SAT: [1] },
      rows: [
        expect.objectContaining({ day: "SAT", period: 1, is_blocked: false }),
        expect.objectContaining({ day: "SAT", period: -1, is_blocked: true, slot_label: "Lunch", interval_type: "MEAL_INTERVAL" }),
        expect.objectContaining({ day: "SAT", period: -2, is_blocked: true, slot_label: "BREAK", interval_type: "INSTITUTIONAL_BREAK" }),
      ],
    });
  });

  it("keeps a removed materialized period out of the draft when the backend rejects the full save", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [
      { ...teachingRows("MON", 1)[0], id: 61, academic_year_id: 20, slot_label: "P1", interval_type: "TEACHING_PERIOD", block_reason: null },
      { id: 62, academic_year_id: 20, day: "MON", period: 2, slot_label: "P2", start_time: "08:50:00", end_time: "09:35:00", duration_minutes: 45, is_blocked: false, interval_type: "TEACHING_PERIOD", block_reason: null },
    ] });
    apiMocks.replacePeriodConfigCalendar.mockRejectedValue(new Error("already materialized as timetable time slots"));
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    const p1Start = await screen.findByLabelText("MON P1 starts");
    await waitFor(() => expect(p1Start).toHaveValue("08:00"));
    const removeP1 = screen.getByRole("button", { name: "Remove MON P1 from draft" });
    await waitFor(() => expect(removeP1).toBeEnabled());
    fireEvent.click(removeP1);
    expect(screen.queryByLabelText("MON P1 starts")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Save per-period calendar" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Save per-period calendar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("already materialized as timetable time slots");
    expect(screen.queryByLabelText("MON P1 starts")).not.toBeInTheDocument();
    expect(screen.getByLabelText("MON P2 starts")).toHaveValue("08:50");
    expect(apiMocks.replacePeriodConfigCalendar).toHaveBeenCalledWith(expect.objectContaining({
      rows: [expect.objectContaining({ day: "MON", period: 2 })],
    }));
  });

  it("caps draft teaching coordinates at sixteen per weekday", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: teachingRows("MON", 16).map((row, index) => ({
      ...row,
      id: index + 70,
      academic_year_id: 20,
      slot_label: `P${index + 1}`,
      interval_type: "TEACHING_PERIOD",
      block_reason: null,
    })) });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    const editPeriodsButton = await screen.findByRole("button", { name: "Edit periods individually" });
    await waitFor(() => expect(editPeriodsButton).toBeEnabled());
    fireEvent.click(editPeriodsButton);

    expect(screen.getByRole("button", { name: "Add teaching period" })).toBeDisabled();
    expect(screen.getByLabelText("MON P16 starts")).toHaveValue("20:30");
  });

  it("uses the raised overall period limit for days without explicit overrides on a new calendar", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    await screen.findByText(/No calendar is saved for this shift/);
    fireEvent.click(screen.getByRole("button", { name: "Start a new calendar from these values" }));
    fireEvent.change(screen.getByRole("spinbutton", { name: "Maximum teaching periods per day" }), { target: { value: "8" } });

    for (const day of ["MON", "TUE", "WED", "THU", "FRI"]) {
      expect(screen.getByRole("spinbutton", { name: `${day} teaching periods` })).toHaveValue(8);
    }
    fireEvent.click(screen.getByRole("button", { name: /Create year and shift calendar/i }));
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalled());

    expect(apiMocks.generateTimeGridFromPreset.mock.calls[0][0]).toMatchObject({
      daily_periods: 8,
      per_day_period_caps: {},
    });
  });

  it("edits metadata for the selected year-scoped shift and reads it back", async () => {
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    const shiftName = await screen.findByRole("textbox", { name: "Shift name" });
    await waitFor(() => expect(shiftName).toHaveValue("Morning Shift"));
    fireEvent.change(shiftName, { target: { value: "Morning Teaching" } });
    fireEvent.click(screen.getByRole("button", { name: /Save shift metadata/i }));

    await waitFor(() => expect(apiMocks.updateCalendarShift).toHaveBeenCalledWith(1, {
      name: "Morning Teaching", is_default: true, is_active: true,
    }));
  });

  it("ignores a calendar response from the previous academic year", async () => {
    let resolvePreviousYear!: (response: { data: Array<Record<string, unknown>> }) => void;
    apiMocks.getPeriodConfigs.mockImplementation((_shift: string, yearId: number) => {
      if (yearId === 20) return new Promise((resolve) => { resolvePreviousYear = resolve; });
      return Promise.resolve({ data: [
        ...teachingRows("MON", 3, 9),
      ] });
    });
    const view = render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);
    await waitFor(() => expect(apiMocks.getPeriodConfigs).toHaveBeenCalledWith("MORNING", 20));

    view.rerender(<YearShiftCalendarEditor academicYearId={21} academicYearLabel="2027–28" onSaved={vi.fn()} />);
    await waitFor(() => expect(screen.getByRole("spinbutton", { name: "MON teaching periods" })).toHaveValue(3));

    resolvePreviousYear({ data: Array.from({ length: 7 }, (_, index) => ({
      day: "MON", period: index + 1, start_time: `${String(8 + index).padStart(2, "0")}:00:00`, duration_minutes: 50, is_blocked: false,
    })) });
    await waitFor(() => expect(screen.getByRole("spinbutton", { name: "MON teaching periods" })).toHaveValue(3));
  });

  it("blocks save after a calendar read failure and lets the user retry before saving", async () => {
    let calendarReadAvailable = false;
    apiMocks.getPeriodConfigs.mockImplementation(() => calendarReadAvailable
      ? Promise.resolve({ data: [
        ...teachingRows("MON", 1),
      ] })
      : Promise.reject(new Error("Calendar schema is unavailable.")));
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27" onSaved={vi.fn()} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Calendar data could not be loaded: Calendar schema is unavailable.");
    expect(screen.getByRole("button", { name: /Save year and shift calendar/i })).toBeDisabled();
    expect(apiMocks.generateTimeGridFromPreset).not.toHaveBeenCalled();

    calendarReadAvailable = true;
    fireEvent.click(screen.getByRole("button", { name: "Retry calendar data" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Save year and shift calendar/i })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: /Save year and shift calendar/i }));
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalledOnce());
  });

  it("requires an explicit new-calendar action when the selected year scope is empty", async () => {
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [] });
    render(<YearShiftCalendarEditor academicYearId={20} academicYearLabel="2026–27 Sem I" onSaved={vi.fn()} />);

    expect(await screen.findByRole("status")).toHaveTextContent("No calendar is saved for this shift in 2026–27 Sem I");
    expect(screen.getByRole("status")).toHaveTextContent("not copied from legacy time slots or another academic period");
    const saveButton = screen.getByRole("button", { name: "Create year and shift calendar" });
    expect(saveButton).toBeDisabled();
    fireEvent.click(saveButton);
    expect(apiMocks.generateTimeGridFromPreset).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Start a new calendar from these values" }));
    expect(screen.getByRole("button", { name: "Create year and shift calendar" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Create year and shift calendar" }));
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalledOnce());
    expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalledWith(expect.objectContaining({
      academic_year_id: 20,
      preset_key: "CUSTOM",
      sync_legacy_time_slots: false,
    }));
  });
});
