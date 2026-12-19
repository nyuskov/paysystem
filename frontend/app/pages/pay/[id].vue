<script setup lang="ts">
const route = useRoute();
const id = route.params.id as string;

const status = ref<"idle" | "loading" | "done" | "error">("idle");
const message = ref("");
const result = ref<"success" | "failed" | null>(null);
const returnUrl = ref<string | null>(null);
const orderId = ref<string | null>(null);
async function pay(success: boolean) {
  status.value = "loading";
  message.value = "";
  try {
    const res: any = await $fetch(`/api/v1/billing/payments/${id}/pay`, {
      method: "POST",
      body: { success },
    });
    result.value = res.status === "success" ? "success" : "failed";
    returnUrl.value = res.return_url ?? null;
    orderId.value = res.order_id ?? null;
    status.value = "done";

    if (returnUrl.value) {
      // даём показать итог и возвращаем на сайт мерчанта
      setTimeout(redirectToMerchant, 1500);
    }
  } catch (e: any) {
    status.value = "error";
    message.value = e?.data?.detail ?? "Не удалось обработать оплату";
  }
}

function redirectToMerchant() {
  if (!returnUrl.value) return;
  const url = new URL(returnUrl.value);
  url.searchParams.set("payment_id", id);
  url.searchParams.set("order_id", orderId.value ?? "");
  url.searchParams.set("status", result.value ?? "");
  navigateTo(url.toString(), { external: true });
}

definePageMeta({ layout: "default" });
</script>

<template>
  <div class="max-w-md mx-auto text-center py-20 space-y-6">
    <template v-if="status !== 'done'">
      <h1 class="text-2xl font-semibold">Оплата заказа</h1>
      <p class="text-sm text-neutral-500">Платёж № {{ id }}</p>
      <div class="flex gap-4 justify-center">
        <UButton
          label="Оплатить"
          :loading="status === 'loading'"
          @click="pay(true)"
        />
        <UButton
          label="Отклонить"
          color="error"
          variant="outline"
          :disabled="status === 'loading'"
          @click="pay(false)"
        />
      </div>
      <p v-if="status === 'error'" class="text-red-500 text-sm">
        {{ message }}
      </p>
    </template>

    <template v-else>
      <h1 class="text-2xl font-semibold">
        {{ result === "success" ? "Платёж прошёл" : "Платёж отклонён" }}
      </h1>
      <p class="text-sm text-neutral-500">Можно закрыть страницу.</p>
    </template>
  </div>
</template>
