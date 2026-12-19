import { describe, expect, it } from "vitest";

import {
  extractErrorDetail,
  formatDate,
  formatMoney,
  PAYMENT_STATUSES,
  paymentStatusLabel,
} from "../../app/utils/format";
import type { PaymentStatus } from "../../app/types/api";

function normalizeSpaces(value: string): string {
  return value.replace(/\u00a0|\u202f/g, " ");
}

describe("formatMoney", () => {
  it("форматирует рубли из минорных единиц", () => {
    expect(normalizeSpaces(formatMoney(150050, "RUB"))).toBe("1 500,50 ₽");
    expect(normalizeSpaces(formatMoney(0, "RUB"))).toBe("0,00 ₽");
  });

  it("форматирует отрицательный баланс", () => {
    expect(normalizeSpaces(formatMoney(-2500, "RUB"))).toContain("-25,00");
  });
});

describe("formatDate", () => {
  it("возвращает локализованную строку даты", () => {
    const iso = "2026-12-19T12:00:00Z";
    expect(formatDate(iso)).toBe(new Date(iso).toLocaleString("ru-RU"));
  });
});

describe("paymentStatusLabel", () => {
  it("имеет русскую подпись для каждого статуса", () => {
    for (const status of PAYMENT_STATUSES) {
      expect(paymentStatusLabel(status)).not.toBe("");
    }
    expect(paymentStatusLabel("succeeded")).toBe("Оплачен");
    expect(paymentStatusLabel("partially_refunded")).toBe("Частичный возврат");
  });

  it("возвращает исходный статус для неизвестного значения", () => {
    expect(paymentStatusLabel("unknown" as PaymentStatus)).toBe("unknown");
  });

  it("список статусов без дублей", () => {
    expect(new Set(PAYMENT_STATUSES).size).toBe(PAYMENT_STATUSES.length);
    expect(PAYMENT_STATUSES).toContain("succeeded");
  });
});

describe("extractErrorDetail", () => {
  it("достаёт detail из ошибки $fetch", () => {
    expect(extractErrorDetail({ data: { detail: "Invalid API key" } })).toBe(
      "Invalid API key",
    );
  });

  it("возвращает undefined для пустых и странных значений", () => {
    expect(extractErrorDetail(undefined)).toBeUndefined();
    expect(extractErrorDetail(null)).toBeUndefined();
    expect(extractErrorDetail({})).toBeUndefined();
    expect(extractErrorDetail({ data: {} })).toBeUndefined();
    expect(extractErrorDetail("boom")).toBeUndefined();
  });
});
