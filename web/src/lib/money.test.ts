import { describe, expect, it } from "vitest";

import { estimateLine, formatAriary, parseAriary } from "./money";

describe("money (Ariary entiers)", () => {
  it("formate avec séparateur de milliers et sans décimale", () => {
    expect(formatAriary(12500)).toMatch(/12\s?500\sAr/);
    expect(formatAriary(0)).toBe("0 Ar");
  });

  it("parse une saisie en entier", () => {
    expect(parseAriary("12 500")).toBe(12500);
    expect(parseAriary("1.000 Ar")).toBe(1000);
    expect(parseAriary("abc")).toBe(0);
  });

  it("estime une ligne (arrondi entier)", () => {
    expect(estimateLine(3, 1000)).toBe(3000);
    expect(estimateLine(2.5, 999)).toBe(2498); // 2497.5 → 2498
  });
});
