import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ErrorState } from "@/components/feedback/error-state";

describe("ErrorState", () => {
  it("announces the error with title and message", () => {
    render(<ErrorState title="Backend unreachable" message="Start the server." />);
    expect(screen.getByRole("alert")).toHaveTextContent("Backend unreachable");
    expect(screen.getByRole("alert")).toHaveTextContent("Start the server.");
  });

  it("renders no retry button without a handler", () => {
    render(<ErrorState title="Oops" message="Nope" />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("calls onRetry when the retry button is clicked", () => {
    const onRetry = vi.fn();
    render(<ErrorState title="Oops" message="Nope" onRetry={onRetry} retryLabel="Retry now" />);
    fireEvent.click(screen.getByRole("button", { name: "Retry now" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
