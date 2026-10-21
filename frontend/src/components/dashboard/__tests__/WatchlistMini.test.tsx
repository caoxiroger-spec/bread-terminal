import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import WatchlistMini from "@/components/dashboard/WatchlistMini";

describe("WatchlistMini", () => {
  it("renders the default watchlist tickers", () => {
    render(<WatchlistMini />);
    expect(screen.getByText("My Watchlist")).toBeInTheDocument();
    for (const t of ["NVDA", "AVGO", "AMD", "MU", "TSM"]) {
      expect(screen.getByText(t)).toBeInTheDocument();
    }
  });

  it("calls onSelect with the ticker when a row is clicked", () => {
    const onSelect = vi.fn();
    render(<WatchlistMini onSelect={onSelect} selected="NVDA" />);
    const row = screen.getByText("AVGO").closest("tr")!;
    fireEvent.click(row);
    expect(onSelect).toHaveBeenCalledWith("AVGO");
  });

  it("highlights the currently selected ticker", () => {
    render(<WatchlistMini selected="TSM" />);
    const row = screen.getByText("TSM").closest("tr")!;
    expect(row.className).toContain("bg-terminal-accent/10");
  });
});
