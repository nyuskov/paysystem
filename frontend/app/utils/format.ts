import type { PaymentStatus } from "../types/api";

export function formatMoney(minor: number, currency: string): string {
  return (minor / 100).toLocaleString("ru-RU", {
    style: "currency",
    currency,
  });
}

export function formatDate(value: string): string {
  return new Date(value).toLocaleString("ru-RU");
}

export const PAYMENT_STATUSES: PaymentStatus[] = [
  "created",
  "requires_action",
  "authorized",
  "succeeded",
  "failed",
  "canceled",
  "partially_refunded",
  "refunded",
];

const PAYMENT_STATUS_LABELS: Record<PaymentStatus, string> = {
  created: "Создан",
  requires_action: "Ожидает оплаты",
  authorized: "Авторизован",
  succeeded: "Оплачен",
  failed: "Ошибка",
  canceled: "Отменён",
  partially_refunded: "Частичный возврат",
  refunded: "Возвращён",
};

export function paymentStatusLabel(status: PaymentStatus): string {
  return PAYMENT_STATUS_LABELS[status] ?? status;
}

export function extractErrorDetail(error: unknown): string | undefined {
  const data = (error as { data?: { detail?: string } } | undefined)?.data;
  return data?.detail;
}
