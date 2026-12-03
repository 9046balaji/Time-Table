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
});
