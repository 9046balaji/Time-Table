import { describe, expect, it } from "vitest";
import { parseWizardDefaults } from "./wizardDefaults";

describe("parseWizardDefaults", () => {
  it("keeps a valid empty institution as an explicit empty configuration", () => {
    expect(parseWizardDefaults({
      faculty: [],
      rooms: [],
      sections: [],
      curricula: {},
      section_curricula: {},
      section_core_counts: {},
    })).toEqual({
      faculty: [],
      rooms: [],
      sections: [],
      curricula: {},
      section_curricula: {},
      section_core_counts: {},
    });
  });

  it("rejects a failed or incomplete response instead of substituting empty arrays", () => {
    expect(() => parseWizardDefaults({ faculty: [], sections: [] })).toThrow(/missing required/i);
  });

  it("accepts both section names and named section records", () => {
    const defaults = parseWizardDefaults({
      faculty: [{ name: " Faculty A " }],
      rooms: [{ id: "R1" }],
      sections: [" SEC-A ", { id: 9, name: "SEC-B" }],
      curricula: { "SEC-A": [], "SEC-B": [] },
    });

    expect(defaults.sections).toEqual([" SEC-A ", { id: 9, name: "SEC-B" }]);
    expect(defaults.faculty[0]?.name).toBe("Faculty A");
  });

  it("rejects unnamed section and faculty records", () => {
    const defaults = { faculty: [], rooms: [], sections: [], curricula: {} };
    expect(() => parseWizardDefaults({ ...defaults, sections: [{ id: 9 }] })).toThrow(/section without a display name/i);
    expect(() => parseWizardDefaults({ ...defaults, faculty: [{ id: 3 }] })).toThrow(/invalid faculty record/i);
  });
});
