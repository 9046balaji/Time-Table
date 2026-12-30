import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BootstrapStructuredEditor } from "../BootstrapStructuredEditor";

vi.mock("next/link", () => ({
  default: ({ children, ...props }: React.PropsWithChildren<Record<string, unknown>>) => <a {...props}>{children}</a>,
}));

describe("BootstrapStructuredEditor shift configuration", () => {
  it("writes section shift assignments and room shift access into the bootstrap payload", () => {
    let latestPayload = "";
    const bootstrapJson = JSON.stringify({
      rooms: [{ code: "R101", room_type: "classroom", capacity: 60, block: "A", allowed_shift_codes: ["REGULAR"] }],
      sections: [{ year_level: 1, label: "A", name: "CSE-A", strength: 50, shift_code: "REGULAR" }],
    });
    const { rerender } = render(
      <BootstrapStructuredEditor
        institution={{
          id: 1,
          name: "Test College",
          short_name: "TEST",
          working_days: ["MON", "TUE", "WED", "THU", "FRI"],
          daily_periods: 7,
          period_duration_minutes: 50,
          morning_start: "09:00",
          is_active: true,
        }}
        bootstrapJson={bootstrapJson}
        onChangeBootstrapJson={(next) => { latestPayload = next; }}
        bootstrapping={false}
        bootstrapAction={null}
        bootstrapPreview={null}
        bootstrapReadbackWarning={null}
        bootstrapResult={null}
        onRunBootstrap={() => undefined}
        onConfirmBootstrap={() => undefined}
        onDiscardBootstrapPreview={() => undefined}
        onSwitchSession={async () => undefined}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Rooms (1)" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Allowed shift codes for R101" }), {
      target: { value: "REGULAR, EVENING" },
    });
    expect(JSON.parse(latestPayload).rooms[0].allowed_shift_codes).toEqual(["REGULAR", "EVENING"]);

    rerender(
      <BootstrapStructuredEditor
        institution={{
          id: 1,
          name: "Test College",
          short_name: "TEST",
          working_days: ["MON", "TUE", "WED", "THU", "FRI"],
          daily_periods: 7,
          period_duration_minutes: 50,
          morning_start: "09:00",
          is_active: true,
        }}
        bootstrapJson={bootstrapJson}
        onChangeBootstrapJson={(next) => { latestPayload = next; }}
        bootstrapping={false}
        bootstrapAction={null}
        bootstrapPreview={null}
        bootstrapReadbackWarning={null}
        bootstrapResult={null}
        onRunBootstrap={() => undefined}
        onConfirmBootstrap={() => undefined}
        onDiscardBootstrapPreview={() => undefined}
        onSwitchSession={async () => undefined}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Sections & Assign/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "Calendar shift for CSE-A" }), {
      target: { value: "EVENING" },
    });
    expect(JSON.parse(latestPayload).sections[0].shift_code).toBe("EVENING");
  });

  it("adds room, faculty, subject and basket rows without guessed configuration values", () => {
    const institution = {
      id: 1,
      name: "Test College",
      short_name: "TEST",
      working_days: ["MON", "TUE", "WED", "THU", "FRI"],
      daily_periods: 7,
      period_duration_minutes: 50,
      morning_start: "09:00",
      is_active: true,
    };

    function StatefulEditor() {
      const [payload, setPayload] = React.useState("{}");
      return (
        <BootstrapStructuredEditor
          institution={institution}
          bootstrapJson={payload}
          onChangeBootstrapJson={setPayload}
          bootstrapping={false}
          bootstrapAction={null}
          bootstrapPreview={null}
          bootstrapReadbackWarning={null}
          bootstrapResult={null}
          onRunBootstrap={() => undefined}
          onConfirmBootstrap={() => undefined}
          onDiscardBootstrapPreview={() => undefined}
          onSwitchSession={async () => undefined}
        />
      );
    }

    render(<StatefulEditor />);
    fireEvent.click(screen.getByRole("button", { name: "Rooms (0)" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Room" }));
    fireEvent.click(screen.getByRole("button", { name: "Faculty (0)" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Faculty" }));
    fireEvent.click(screen.getByRole("button", { name: "Courses & Baskets (0)" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Course" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Basket" }));
    fireEvent.click(screen.getByRole("button", { name: "Advanced JSON" }));

    const payload = JSON.parse((screen.getByLabelText(/Bootstrap Payload JSON/) as HTMLTextAreaElement).value);
    expect(payload.rooms[0]).toEqual({});
    expect(payload.faculty[0]).toEqual({});
    expect(payload.subjects[0]).toEqual({});
    expect(payload.elective_baskets[0]).toEqual({});
  });
});
