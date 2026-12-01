import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Table, Td } from "@/components/ui";

describe("Table, as cards on a phone", () => {
  it("carries every column head as a CSS variable the phone styles read, and keeps a real table", () => {
    const { container } = render(
      <Table caption="Objectives" head={["Objective", "Window", "Status"]}>
        <tr><Td>Arrival coverage</Td><Td>7 d</Td><Td>Not met</Td></tr>
      </Table>,
    );
    const table = container.querySelector("table")!;
    expect(table.classList.contains("stack-table")).toBe(true);
    expect(table.style.getPropertyValue("--h1")).toBe('"Objective"');
    expect(table.style.getPropertyValue("--h2")).toBe('"Window"');
    expect(table.style.getPropertyValue("--h3")).toBe('"Status"');
    expect(container.querySelectorAll("thead th")).toHaveLength(3); // still a table for assistive tech
    expect(container.querySelector('[role="region"]')?.getAttribute("aria-label")).toBe("Objectives, scrollable");
  });

  it("escapes a head that holds a quote", () => {
    const { container } = render(<Table caption="c" head={['The "best" one']}><tr><Td>x</Td></tr></Table>);
    expect(container.querySelector("table")!.style.getPropertyValue("--h1")).toBe('"The \\"best\\" one"');
  });
});
