declare module "#app" {
  interface NuxtApp {
    $api: typeof $fetch
  }
}

export default defineNuxtPlugin(() => {
  const token = useCookie<string | null>("auth_token");

  return {
    provide: {
      api: $fetch.create({
        baseURL: "/api/v1",
        onRequest({ options }) {
          if (token.value) {
            options.headers = new Headers(options.headers);
            options.headers.set("Authorization", `Bearer ${token.value}`);
          }
        },
      }),
    },
  };
});
