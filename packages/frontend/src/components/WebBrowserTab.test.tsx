// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { WebBrowserTab } from "./WebBrowserTab";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

it("switches between static files and a remembered server", async () => {
  const fetchPreview = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ url: "https://7878.preview.example.net/" }),
  });
  vi.stubGlobal("fetch", fetchPreview);
  const { unmount } = render(<WebBrowserTab repository="repo" />);
  expect(screen.getByTitle("Repository web browser")).toHaveAttribute(
    "src",
    "/api/repositories/repo/web",
  );
  fireEvent.change(screen.getByLabelText("Preview source"), {
    target: { value: "manual" },
  });
  fireEvent.change(screen.getByLabelText("Local server port"), {
    target: { value: "0" },
  });
  expect(screen.getByRole("button", { name: "Open" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Local server port"), {
    target: { value: "7878" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  await waitFor(() => {
    expect(screen.getByTitle("Repository web browser")).toHaveAttribute(
      "src",
      "https://7878.preview.example.net/",
    );
  });
  expect(fetchPreview).toHaveBeenCalledWith(
    "/api/repositories/repo/web-preview/7878",
    expect.objectContaining({ signal: expect.any(AbortSignal) }),
  );
  fireEvent.change(screen.getByLabelText("Preview source"), {
    target: { value: "files" },
  });
  expect(screen.getByTitle("Repository web browser")).toHaveAttribute(
    "src",
    "/api/repositories/repo/web",
  );
  unmount();
  render(<WebBrowserTab repository="repo" />);
  expect(
    screen.getByRole("option", { name: "localhost:7878" }),
  ).toBeInTheDocument();
  expect(screen.getByTitle("Repository web browser")).toHaveAttribute(
    "src",
    "/api/repositories/repo/web",
  );
});
