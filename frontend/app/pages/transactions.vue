<script setup lang="ts">
definePageMeta({
  layout: "dashboard",
  middleware: "auth",
});

const { $api } = useNuxtApp();

const {
  data: payments,
  status,
  refresh,
} = await useAsyncData(
  "billing-transactions",
  () => $api<any[]>("/billing/transactions"),
  { default: () => [] },
);

const statusFilter = ref("all");
const selectedPayment = ref<any | null>(null);
const loadingDetail = ref(false);

const statuses = [
  { label: "Все статусы", value: "all" },
  { label: "Created", value: "created" },
  { label: "Requires action", value: "requires_action" },
  { label: "Authorized", value: "authorized" },
  { label: "Succeeded", value: "succeeded" },
  { label: "Failed", value: "failed" },
  { label: "Canceled", value: "canceled" },
  { label: "Partially refunded", value: "partially_refunded" },
  { label: "Refunded", value: "refunded" },
];

const filtered = computed(() => {
  const list = (payments.value as any[]) ?? [];
  if (statusFilter.value === "all") return list;
  return list.filter((p) => p.status === statusFilter.value);
});

const statusColor: Record<
  string,
  "neutral" | "warning" | "success" | "error" | "primary"
> = {
  created: "neutral",
  requires_action: "warning",
  authorized: "primary",
  succeeded: "success",
  failed: "error",
  canceled: "neutral",
  partially_refunded: "warning",
  refunded: "primary",
};

function formatMoney(minor: number, currency: string) {
  return (minor / 100).toLocaleString("ru-RU", { style: "currency", currency });
}

function formatDate(value: string) {
  return new Date(value).toLocaleString("ru-RU");
}

async function openPayment(id: string) {
  loadingDetail.value = true;
  try {
    selectedPayment.value = await $api(`/billing/transactions/${id}`);
  } finally {
    loadingDetail.value = false;
  }
}

async function refreshAll() {
  await refresh();
}
</script>

<template>
  <UDashboardPanel id="transactions">
    <template #header>
      <UDashboardNavbar title="Платежи">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
        <template #right>
          <UButton
            icon="i-lucide-refresh-cw"
            variant="ghost"
            @click="refreshAll"
          />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="space-y-4">
        <div class="flex items-center gap-2">
          <USelect v-model="statusFilter" :items="statuses" class="w-56" />
          <span class="text-sm text-neutral-500">
            Найдено: {{ filtered.length }}
          </span>
        </div>

        <div class="overflow-x-auto rounded-lg border border-default">
          <table class="w-full text-sm">
            <thead class="bg-elevated/50 text-left">
              <tr>
                <th class="p-3">Заказ</th>
                <th class="p-3">Сумма</th>
                <th class="p-3">Статус</th>
                <th class="p-3">Магазин</th>
                <th class="p-3">Создан</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="status === 'pending'">
                <td colspan="5" class="p-4 text-center text-neutral-500">
                  Загрузка…
                </td>
              </tr>
              <tr v-else-if="!filtered.length">
                <td colspan="5" class="p-4 text-center text-neutral-500">
                  Платежей нет
                </td>
              </tr>
              <tr
                v-for="payment in filtered"
                :key="payment.id"
                class="border-t border-default cursor-pointer hover:bg-elevated/30"
                @click="openPayment(payment.id)"
              >
                <td class="p-3">
                  <div class="font-medium">{{ payment.order_id }}</div>
                  <div class="text-xs text-neutral-500">{{ payment.id }}</div>
                </td>
                <td class="p-3 font-medium">
                  {{ formatMoney(payment.amount_minor, payment.currency) }}
                </td>
                <td class="p-3">
                  <UBadge
                    :color="statusColor[payment.status] ?? 'neutral'"
                    variant="subtle"
                  >
                    {{ payment.status }}
                  </UBadge>
                </td>
                <td class="p-3 text-xs text-neutral-500">
                  {{ payment.store_id }}
                </td>
                <td class="p-3 text-xs text-neutral-500">
                  {{ formatDate(payment.created_at) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <UCard v-if="selectedPayment">
          <template #header>
            <div class="flex items-center justify-between">
              <div class="font-medium">
                Платёж {{ selectedPayment.order_id }}
              </div>
              <UButton
                icon="i-lucide-x"
                variant="ghost"
                size="sm"
                @click="selectedPayment = null"
              />
            </div>
          </template>

          <div class="grid gap-4 md:grid-cols-2 text-sm">
            <div class="space-y-1">
              <div>
                <span class="text-neutral-500">ID: </span
                >{{ selectedPayment.id }}
              </div>
              <div>
                <span class="text-neutral-500">Сумма: </span>
                {{
                  formatMoney(
                    selectedPayment.amount_minor,
                    selectedPayment.currency,
                  )
                }}
              </div>
              <div>
                <span class="text-neutral-500">Комиссия / нетто: </span>
                {{
                  formatMoney(
                    selectedPayment.fee_amount_minor,
                    selectedPayment.currency,
                  )
                }}
                /
                {{
                  formatMoney(
                    selectedPayment.net_amount_minor,
                    selectedPayment.currency,
                  )
                }}
              </div>
              <div>
                <span class="text-neutral-500">Провайдер: </span
                >{{ selectedPayment.provider }}
              </div>
              <div v-if="selectedPayment.description">
                <span class="text-neutral-500">Описание: </span
                >{{ selectedPayment.description }}
              </div>
            </div>

            <div>
              <div class="font-medium mb-2">История статусов</div>
              <ul class="space-y-1 text-xs">
                <li
                  v-for="event in selectedPayment.events"
                  :key="event.id"
                  class="flex justify-between gap-2"
                >
                  <span>{{ event.event_type }}</span>
                  <span class="text-neutral-500">
                    {{ formatDate(event.created_at) }}
                  </span>
                </li>
              </ul>
            </div>
          </div>

          <div v-if="selectedPayment.refunds?.length" class="mt-4">
            <div class="font-medium mb-2">Возвраты</div>
            <ul class="space-y-1 text-sm">
              <li
                v-for="refund in selectedPayment.refunds"
                :key="refund.id"
                class="flex justify-between gap-2"
              >
                <span>{{
                  formatMoney(refund.amount_minor, selectedPayment.currency)
                }}</span>
                <span class="text-xs text-neutral-500">{{
                  refund.status
                }}</span>
              </li>
            </ul>
          </div>
        </UCard>
      </div>
    </template>
  </UDashboardPanel>
</template>
