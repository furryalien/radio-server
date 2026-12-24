import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import SettingsField from "./SettingsField.jsx";

const spec = { key: "server.restart_command", type: "string", description: "d", required: false };
const field = (extra) => (
  <SettingsField spec={{ ...spec, ...extra }} value="cmd" onChange={() => {}} />
);

describe("SettingsField", () => {
  it("disables a host-only setting and says where to change it", () => {
    render(field({ editable: false }));
    expect(screen.getByRole("textbox").disabled).toBe(true);
    expect(screen.getByText(/Read-only here/)).toBeTruthy();
  });

  it("stays editable when an older server sends no flag", () => {
    render(field({}));
    expect(screen.getByRole("textbox").disabled).toBe(false);
    expect(screen.queryByText(/Read-only here/)).toBeNull();
  });
});
