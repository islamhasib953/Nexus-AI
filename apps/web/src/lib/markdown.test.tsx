import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Markdown, renderInline, safeHref } from "./markdown";

describe("Markdown", () => {
  it("renders headings, emphasis, code, lists, quotes, rules and tables", () => {
    const { container } = render(<Markdown text={"# Title\n\nSome **bold**, *it*, __also bold__ and `code`.\n\n- one\n- two\n\n1. first\n2) second\n\n> quoted\n> more\n\n---\n\n| a | b |\n|---|---|\n| 1 | 2 |\n| 3 |\n\n```js\nconst x = 1;\n```\ntail line\nnext"} />);
    expect(screen.getByRole("heading", { name: "Title" })).toBeInTheDocument();
    expect(container.querySelectorAll("strong")).toHaveLength(2);
    expect(container.querySelector("em")).toHaveTextContent("it");
    expect(container.querySelector("p code")).toHaveTextContent("code");
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(container.querySelector("blockquote")).toHaveTextContent("quoted more");
    expect(container.querySelector("hr")).not.toBeNull();
    expect(container.querySelectorAll("table tbody tr")).toHaveLength(2);
    expect(container.querySelector("pre code")).toHaveTextContent("const x = 1;");
    expect(container.querySelector("br")).not.toBeNull();
  });

  it("never turns model output into markup or unsafe links", () => {
    const { container } = render(<Markdown text={'<img src=x onerror=alert(1)> [bad](javascript:alert(1)) [ok](https://example.com) [mail](mailto:a@b.co)'} />);
    expect(container.querySelector("img")).toBeNull();
    const links = Array.from(container.querySelectorAll("a"));
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["https://example.com", "mailto:a@b.co"]);
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    expect(container).toHaveTextContent("<img src=x onerror=alert(1)>");
    expect(safeHref("data:text/html,x")).toBeNull();
  });

  it("treats very long heading-like lines as paragraphs and renders citations as buttons", async () => {
    const onCite = vi.fn();
    const long = `# ${"word ".repeat(30)}`;
    const { container } = render(<Markdown text={`${long}\n\nSee policy [2].`} onCite={onCite} />);
    expect(container.querySelector("h3")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Source 2" }));
    expect(onCite).toHaveBeenCalledWith(2);
    expect(renderInline("plain [3]")).toContain("[3]");
  });
});
