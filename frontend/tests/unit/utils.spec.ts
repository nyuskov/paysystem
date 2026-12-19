import { afterEach, describe, expect, it, vi } from "vitest";

import { randomFrom, randomInt } from "../../app/utils";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("randomInt", () => {
  it("возвращает границы диапазона при крайних значениях Math.random", () => {
    vi.spyOn(Math, "random").mockReturnValue(0);
    expect(randomInt(1, 10)).toBe(1);

    vi.spyOn(Math, "random").mockReturnValue(0.999999);
    expect(randomInt(1, 10)).toBe(10);
  });

  it("возвращает значение внутри диапазона", () => {
    vi.spyOn(Math, "random").mockReturnValue(0.5);
    const value = randomInt(5, 5);
    expect(value).toBe(5);
  });
});

describe("randomFrom", () => {
  it("возвращает элемент массива по индексу из Math.random", () => {
    vi.spyOn(Math, "random").mockReturnValue(0);
    expect(randomFrom(["a", "b", "c"])).toBe("a");

    vi.spyOn(Math, "random").mockReturnValue(0.9);
    expect(randomFrom(["a", "b", "c"])).toBe("c");
  });
});
