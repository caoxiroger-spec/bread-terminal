import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import NumberInput from "./NumberInput";

describe("NumberInput financial display", () => {
  it("shows two decimals when idle and full precision while focused", () => {
    const onChange = vi.fn();
    render(<NumberInput name="利润表!B4" value={3778.915} percent={false} onChange={onChange} />);
    const input = screen.getByRole("textbox", { name: "利润表!B4" });
    expect(input).toHaveValue("3,778.92");
    fireEvent.focus(input);
    expect(input).toHaveValue("3778.915");
    fireEvent.blur(input);
    expect(input).toHaveValue("3,778.92");
    expect(onChange).not.toHaveBeenCalled();
  });
  it("does not write a rounded value back when focus and blur do not change the number", () => {
    const onChange = vi.fn();
    render(<NumberInput name="收入" value={269.14} percent={false} onChange={onChange} />);
    const input = screen.getByRole("textbox", { name: "收入" });
    fireEvent.focus(input);
    fireEvent.blur(input);
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "269.14" } });
    fireEvent.blur(input);
    expect(onChange).not.toHaveBeenCalled();
  });
  it("commits only a real edit and keeps percent inputs unpadded", () => {
    const amount = vi.fn();
    const { rerender } = render(<NumberInput name="预测" value={3778.915} percent={false} onChange={amount} />);
    const amountInput = screen.getByRole("textbox", { name: "预测" });
    fireEvent.focus(amountInput);
    fireEvent.change(amountInput, { target: { value: "3800.5" } });
    expect(amount).toHaveBeenCalledTimes(1);
    expect(amount).toHaveBeenCalledWith(3800.5);
    rerender(<NumberInput name="预测" value={3800.5} percent={false} onChange={amount} />);
    fireEvent.blur(amountInput);
    expect(amountInput).toHaveValue("3,800.50");

    const percent = vi.fn();
    render(<NumberInput name="增长率" value={0.2} percent={true} onChange={percent} />);
    const growth = screen.getByRole("textbox", { name: "增长率" });
    expect(growth).toHaveValue("20");
    fireEvent.focus(growth);
    fireEvent.blur(growth);
    expect(growth).toHaveValue("20");
    expect(percent).not.toHaveBeenCalled();
  });
});

  it("keeps a pending edit visible on blur until the parent value catches up", () => {
    const onChange = vi.fn();
    render(<NumberInput name="待写入" value={269.14} percent={false} onChange={onChange} />);
    const input = screen.getByRole("textbox", { name: "待写入" });
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "270" } });
    expect(onChange).toHaveBeenCalledWith(270);
    fireEvent.blur(input);
    expect(input).toHaveValue("270.00");
  });
