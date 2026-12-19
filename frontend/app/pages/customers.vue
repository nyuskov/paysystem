<script setup lang="ts">
import type {
  ApiKey,
  ApiKeyCreated,
  Balance,
  MerchantStore,
  WebhookEndpoint,
} from "~/types/api";
import { extractErrorDetail, formatMoney } from "~/utils/format";

definePageMeta({
  layout: "dashboard",
  middleware: "auth",
});

const { $api } = useNuxtApp();
const toast = useToast();

const { data: stores, refresh: refreshStores } = await useAsyncData(
  "billing-merchants",
  () => $api<MerchantStore[]>("/billing/merchants"),
  { default: () => [] as MerchantStore[] },
);

const newName = ref("");
const newWebsite = ref("");
const creatingStore = ref(false);

const selectedId = ref<string | null>(stores.value?.[0]?.id ?? null);
const selectedStore = computed(
  () => stores.value?.find((store) => store.id === selectedId.value) ?? null,
);

const keys = ref<ApiKey[]>([]);
const endpoints = ref<WebhookEndpoint[]>([]);
const balances = ref<Record<string, number>>({});
const createdKey = ref<string | null>(null);
const keyName = ref("default");
const newWebhookUrl = ref("");

async function loadStoreDetails(id: string | null) {
  createdKey.value = null;
  if (!id) {
    keys.value = [];
    endpoints.value = [];
    balances.value = {};
    return;
  }
  try {
    const [k, w, b] = await Promise.all([
      $api<ApiKey[]>(`/billing/merchants/${id}/api-keys`),
      $api<WebhookEndpoint[]>(`/billing/merchants/${id}/webhook-endpoints`),
      $api<Balance>(`/billing/merchants/${id}/balance`),
    ]);
    keys.value = k;
    endpoints.value = w;
    balances.value = b.balances ?? {};
  } catch {
    toast.add({
      title: "Не удалось загрузить данные магазина",
      color: "error",
    });
  }
}

await loadStoreDetails(selectedId.value);

async function selectStore(id: string) {
  selectedId.value = id;
  await loadStoreDetails(id);
}

async function createStore() {
  if (!newName.value || !newWebsite.value) return;
  creatingStore.value = true;
  try {
    const store = await $api<MerchantStore>("/billing/merchants", {
      method: "POST",
      body: { name: newName.value, website_url: newWebsite.value },
    });
    newName.value = "";
    newWebsite.value = "";
    await refreshStores();
    await selectStore(store.id);
    toast.add({ title: "Магазин создан", color: "success" });
  } catch (e: unknown) {
    toast.add({
      title: "Ошибка создания",
      description: extractErrorDetail(e),
      color: "error",
    });
  } finally {
    creatingStore.value = false;
  }
}

async function deleteStore(id: string) {
  try {
    await $api(`/billing/merchants/${id}`, { method: "DELETE" });
    await refreshStores();
    if (selectedId.value === id) {
      selectedId.value = stores.value?.[0]?.id ?? null;
    }
    await loadStoreDetails(selectedId.value);
    toast.add({ title: "Магазин удалён", color: "success" });
  } catch (e: unknown) {
    toast.add({
      title: "Не удалось удалить",
      description: extractErrorDetail(e),
      color: "error",
    });
  }
}

async function createApiKey() {
  if (!selectedId.value) return;
  try {
    const res = await $api<ApiKeyCreated>(
      `/billing/merchants/${selectedId.value}/api-keys`,
      {
        method: "POST",
        body: { name: keyName.value || "default", livemode: true },
      },
    );
    createdKey.value = res.api_key;
    await loadStoreDetails(selectedId.value);
    toast.add({ title: "Ключ создан", color: "success" });
  } catch (e: unknown) {
    toast.add({
      title: "Ошибка",
      description: extractErrorDetail(e),
      color: "error",
    });
  }
}

async function revokeApiKey(keyId: string) {
  if (!selectedId.value) return;
  await $api(`/billing/merchants/${selectedId.value}/api-keys/${keyId}`, {
    method: "DELETE",
  });
  await loadStoreDetails(selectedId.value);
  toast.add({ title: "Ключ отозван", color: "success" });
}

async function addWebhook() {
  if (!selectedId.value || !newWebhookUrl.value) return;
  try {
    await $api(`/billing/merchants/${selectedId.value}/webhook-endpoints`, {
      method: "POST",
      body: { url: newWebhookUrl.value },
    });
    newWebhookUrl.value = "";
    await loadStoreDetails(selectedId.value);
    toast.add({ title: "Вебхук добавлен", color: "success" });
  } catch (e: unknown) {
    toast.add({
      title: "Ошибка",
      description: extractErrorDetail(e),
      color: "error",
    });
  }
}

async function toggleWebhook(ep: WebhookEndpoint) {
  if (!selectedId.value) return;
  await $api(
    `/billing/merchants/${selectedId.value}/webhook-endpoints/${ep.id}`,
    { method: "PATCH", body: { enabled: !ep.enabled } },
  );
  await loadStoreDetails(selectedId.value);
}

async function deleteWebhook(epId: string) {
  if (!selectedId.value) return;
  await $api(
    `/billing/merchants/${selectedId.value}/webhook-endpoints/${epId}`,
    { method: "DELETE" },
  );
  await loadStoreDetails(selectedId.value);
}

function copy(text: string) {
  navigator.clipboard.writeText(text);
  toast.add({ title: "Скопировано", color: "success" });
}

const balanceEntries = computed(() => Object.entries(balances.value));
</script>

<template>
  <UDashboardPanel id="stores">
    <template #header>
      <UDashboardNavbar title="Магазины">
        <template #leading>
          <UDashboardSidebarCollapse />
        </template>
      </UDashboardNavbar>
    </template>

    <template #body>
      <div class="grid gap-6 lg:grid-cols-3">
        <div class="space-y-4">
          <UCard>
            <template #header>
              <div class="font-medium">Новый магазин</div>
            </template>
            <form class="space-y-3" @submit.prevent="createStore">
              <UInput
                v-model="newName"
                placeholder="Название магазина"
                class="w-full"
              />
              <UInput
                v-model="newWebsite"
                placeholder="https://shop.example.com"
                class="w-full"
              />
              <UButton
                type="submit"
                label="Создать"
                block
                :loading="creatingStore"
              />
            </form>
          </UCard>

          <UCard>
            <template #header>
              <div class="font-medium">Мои магазины</div>
            </template>
            <p v-if="!stores?.length" class="text-sm text-neutral-500">
              Пока нет магазинов.
            </p>
            <div class="space-y-2">
              <div
                v-for="store in stores"
                :key="store.id"
                class="flex items-center justify-between gap-2 rounded-md border p-2 cursor-pointer"
                :class="
                  store.id === selectedId ? 'border-primary' : 'border-default'
                "
                @click="selectStore(store.id)"
              >
                <div class="min-w-0">
                  <div class="font-medium truncate">
                    {{ store.name }}
                  </div>
                  <div class="text-xs text-neutral-500 truncate">
                    {{ store.website_url }}
                  </div>
                </div>
                <UButton
                  icon="i-lucide-trash"
                  color="error"
                  variant="ghost"
                  size="sm"
                  @click.stop="deleteStore(store.id)"
                />
              </div>
            </div>
          </UCard>
        </div>

        <div v-if="selectedStore" class="lg:col-span-2 space-y-6">
          <UCard>
            <template #header>
              <div class="flex items-center justify-between">
                <div class="font-medium">
                  {{ selectedStore.name }}
                </div>
                <UBadge variant="subtle">
                  {{ selectedStore.website_url }}
                </UBadge>
              </div>
            </template>
            <div class="space-y-1 text-sm">
              <div>
                <span class="text-neutral-500">ID: </span>{{ selectedStore.id }}
              </div>
              <div>
                <span class="text-neutral-500">Баланс: </span>
                <span v-if="!balanceEntries.length">0</span>
                <span
                  v-for="[cur, val] in balanceEntries"
                  :key="cur"
                  class="mr-3"
                >
                  {{ formatMoney(val, cur) }}
                </span>
              </div>
            </div>
          </UCard>

          <UCard>
            <template #header>
              <div class="flex items-center justify-between">
                <div class="font-medium">API-ключи</div>
                <div class="flex gap-2">
                  <UInput
                    v-model="keyName"
                    placeholder="Название"
                    class="w-36"
                    size="sm"
                  />
                  <UButton
                    label="Создать ключ"
                    size="sm"
                    @click="createApiKey"
                  />
                </div>
              </div>
            </template>
            <div
              v-if="createdKey"
              class="mb-4 rounded-md bg-green-50 p-3 text-sm dark:bg-green-950"
            >
              <div class="font-medium mb-1">
                Ключ создан — скопируйте, он больше не покажется:
              </div>
              <div class="flex items-center gap-2">
                <code class="break-all">{{ createdKey }}</code>
                <UButton
                  icon="i-lucide-copy"
                  size="xs"
                  variant="ghost"
                  @click="copy(createdKey)"
                />
              </div>
            </div>
            <p v-if="!keys.length" class="text-sm text-neutral-500">
              Ключей пока нет.
            </p>
            <div v-else class="space-y-2">
              <div
                v-for="key in keys"
                :key="key.id"
                class="flex items-center justify-between gap-3 rounded-md border p-2"
              >
                <div>
                  <div class="font-medium text-sm">
                    {{ key.name }}
                    <span class="text-xs text-neutral-500">
                      {{ key.key_prefix }}…
                    </span>
                  </div>
                  <div class="text-xs text-neutral-500">
                    {{ key.livemode ? "live" : "test" }} · создан
                    {{ new Date(key.created_at).toLocaleDateString("ru-RU") }}
                    <template v-if="key.revoked_at">
                      · отозван
                      {{ new Date(key.revoked_at).toLocaleDateString("ru-RU") }}
                    </template>
                  </div>
                </div>
                <UButton
                  v-if="!key.revoked_at"
                  label="Отозвать"
                  size="xs"
                  color="error"
                  variant="outline"
                  @click="revokeApiKey(key.id)"
                />
                <UBadge v-else color="error" variant="subtle"> отозван </UBadge>
              </div>
            </div>
          </UCard>

          <UCard>
            <template #header>
              <div class="flex items-center justify-between">
                <div class="font-medium">Вебхуки</div>
                <div class="flex gap-2">
                  <UInput
                    v-model="newWebhookUrl"
                    placeholder="https://shop.example.com/webhook"
                    class="w-72"
                    size="sm"
                  />
                  <UButton label="Добавить" size="sm" @click="addWebhook" />
                </div>
              </div>
            </template>
            <p v-if="!endpoints.length" class="text-sm text-neutral-500">
              Вебхуки не настроены.
            </p>
            <div v-else class="space-y-2">
              <div
                v-for="ep in endpoints"
                :key="ep.id"
                class="rounded-md border p-3 space-y-2"
              >
                <div class="flex items-center justify-between gap-3">
                  <div class="text-sm break-all">
                    {{ ep.url }}
                  </div>
                  <div class="flex items-center gap-2">
                    <UButton
                      :label="ep.enabled ? 'Включён' : 'Выключен'"
                      size="xs"
                      :color="ep.enabled ? 'success' : 'neutral'"
                      variant="subtle"
                      @click="toggleWebhook(ep)"
                    />
                    <UButton
                      icon="i-lucide-trash"
                      size="xs"
                      color="error"
                      variant="ghost"
                      @click="deleteWebhook(ep.id)"
                    />
                  </div>
                </div>
                <div class="flex items-center gap-2 text-xs text-neutral-500">
                  <span>Секрет подписи:</span>
                  <code class="break-all">{{ ep.secret }}</code>
                  <UButton
                    icon="i-lucide-copy"
                    size="xs"
                    variant="ghost"
                    @click="copy(ep.secret)"
                  />
                </div>
              </div>
            </div>
          </UCard>
        </div>

        <div v-else class="lg:col-span-2">
          <UCard>
            <p class="text-sm text-neutral-500">
              Создайте магазин, чтобы получить API-ключ и принимать платежи.
            </p>
          </UCard>
        </div>
      </div>
    </template>
  </UDashboardPanel>
</template>
