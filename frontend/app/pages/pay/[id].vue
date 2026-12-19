<script setup lang="ts">
import type { Checkout, PaymentStatus } from "~/types/api";
import { extractErrorDetail, formatMoney } from "~/utils/format";

const route = useRoute();
const id = route.params.id as string;

const {
  data: checkout,
  error,
  refresh,
} = await useFetch<Checkout>(`/api/v1/checkout/${id}`);

const loading = ref(false);
const message = ref("");

const amount = computed(() => {
  if (!checkout.value) return "";
  return formatMoney(checkout.value.amount_minor, checkout.value.currency);
});

const payableStatuses: PaymentStatus[] = [
  "created",
  "requires_action",
  "authorized",
];

const isProcessed = computed(
  () => !!checkout.value && !payableStatuses.includes(checkout.value.status),
);

const resultTitle = computed(() => {
  const status = checkout.value?.status;
  if (status === "succeeded") return "Платёж прошёл";
  if (status === "failed") return "Платёж отклонён";
  if (status === "canceled") return "Платёж отменён";
  if (status === "refunded") return "Платёж возвращён";
  if (status === "partially_refunded") return "Платёж частично возвращён";
  return "Платёж обработан";
});

async function simulate(success: boolean) {
  loading.value = true;
  message.value = "";
  try {
    const res = await $fetch<Checkout>(`/api/v1/checkout/${id}/simulate`, {
      method: "POST",
      body: { success },
    });
    await refresh();
    if (res.return_url) {
      setTimeout(() => redirectToMerchant(res), 1500);
    }
  } catch (e: unknown) {
    message.value = extractErrorDetail(e) ?? "Не удалось обработать оплату";
  } finally {
    loading.value = false;
  }
}

function redirectToMerchant(res: Checkout) {
  if (!res?.return_url) return;
  const url = new URL(res.return_url);
  url.searchParams.set("payment_id", id);
  url.searchParams.set("order_id", res.order_id ?? "");
  url.searchParams.set("status", res.status ?? "");
  navigateTo(url.toString(), { external: true });
}

onMounted(() => {
  const url = checkout.value?.checkout_url;
  if (url && !url.includes(`/pay/${id}`)) {
    navigateTo(url, { external: true });
  }
});

definePageMeta({ layout: "default" });
</script>

<template>
  <div class="max-w-md mx-auto text-center py-20 space-y-6">
    <div v-if="error" class="space-y-2">
      <h1 class="text-2xl font-semibold">Платёж не найден</h1>
      <p class="text-sm text-neutral-500">Проверьте ссылку оплаты.</p>
    </div>

    <template v-else-if="checkout">
      <h1 class="text-2xl font-semibold">
        {{ checkout.store_name }}
      </h1>
      <p class="text-sm text-neutral-500">Заказ {{ checkout.order_id }}</p>

      <div v-if="!isProcessed" class="space-y-4">
        <div class="text-3xl font-bold">
          {{ amount }}
        </div>
        <p v-if="checkout.description" class="text-sm text-neutral-500">
          {{ checkout.description }}
        </p>

        <div v-if="checkout.can_simulate" class="space-y-3">
          <p class="text-xs text-neutral-400">
            Демо-режим оплаты (провайдер fake)
          </p>
          <div class="flex gap-4 justify-center">
            <UButton
              label="Оплатить"
              :loading="loading"
              @click="simulate(true)"
            />
            <UButton
              label="Отклонить"
              color="error"
              variant="outline"
              :disabled="loading"
              @click="simulate(false)"
            />
          </div>
        </div>
        <p v-else class="text-sm text-neutral-500">
          Оплата выполняется на стороне платёжного провайдера.
        </p>
        <p v-if="message" class="text-red-500 text-sm">
          {{ message }}
        </p>
      </div>

      <div v-else class="space-y-3">
        <h2 class="text-xl font-semibold">
          {{ resultTitle }}
        </h2>
        <UButton
          v-if="checkout.return_url"
          label="Вернуться в магазин"
          @click="redirectToMerchant(checkout)"
        />
        <p v-else class="text-sm text-neutral-500">Можно закрыть страницу.</p>
      </div>
    </template>
  </div>
</template>
