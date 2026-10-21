import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import ValuationCards from "@/components/dashboard/ValuationCards";

const cases = {
  bear: { label: "Bear", price: 845, upside: -20.6, color: "#ff6b6b" },
  base: { label: "Base", price: 1141, upside: 7.17, color: "#4ea1ff" },
  bull: { label: "Bull", price: 1374, upside: 29.0, color: "#39d98a" },
};

describe("ValuationCards", () => {
  it("renders scenario labels and the base price", () => {
    render(
      <ValuationCards
        cases={cases}
        currentPrice={1064.69}
        probabilityWeighted={1151.7}
      />
    );
    expect(screen.getByText("DCF Valuation (FCFF)")).toBeInTheDocument();
    expect(screen.getByText("Bear Case")).toBeInTheDocument();
    expect(screen.getByText("Base Case")).toBeInTheDocument();
    expect(screen.getByText("Bull Case")).toBeInTheDocument();
    expect(screen.getByText("$1,141.00")).toBeInTheDocument();
  });

  it("fires callbacks when the action buttons are clicked", () => {
    const onViewModel = vi.fn();
    const onExportExcel = vi.fn();
    render(
      <ValuationCards
        cases={cases}
        currentPrice={1064.69}
        probabilityWeighted={1151.7}
        onViewModel={onViewModel}
        onExportExcel={onExportExcel}
      />
    );
    fireEvent.click(screen.getByText("View DCF Model"));
    expect(onViewModel).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByText("Export Excel"));
    expect(onExportExcel).toHaveBeenCalledTimes(1);
  });
});
