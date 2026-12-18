export default defineNuxtRouteMiddleware((to, from) => {
  const token = useCookie("auth_token");
  const isAuthPage = ["/login", "/register", "/"].find((x) => x === to.path);

  // Если токена нет и пользователь пытается зайти в личный кабинет — выкидываем на /login
  if (!token.value && !isAuthPage) {
    return navigateTo("/login");
  }

  if (token.value && isAuthPage) {
    // Перенаправляем его в личный кабинет
    return navigateTo("/customers");
  }
});
